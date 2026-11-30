import { createRuntime } from './runtime.js?v=providers-1'

const runtime = createRuntime()
const byId = id => document.getElementById(id)
const resultLabels = { matched: '入选', excluded: '排除', unknown: '无法判定' }
const operatorLabels = { gt: '>', gte: '≥', lt: '<', lte: '≤', eq: '=' }
const localModel = '__local__'
const modelStatusLabels = {
  unconfigured: '尚未配置', unchecked: '待检测', available: '可用', unavailable: '不可用'
}
const modelFailureMessages = {
  authentication: '服务商未接受 API 密钥。',
  permission: '配置的账号无权调用该模型。',
  model: '服务商找不到该模型或接入点。',
  rate_limit: '请求触发了服务商限流。',
  upstream: '服务商暂时无法处理请求。',
  timeout: '连接检测超时。',
  network: '暂时无法连接到服务商。',
  invalid_response: '模型没有返回有效的检测结果。',
  refusal: '模型拒绝了检测请求。',
  incomplete: '模型未完成检测响应。',
  request: '服务商拒绝了检测请求。',
  request_failed: '暂时无法读取模型检测结果。'
}
const numberFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 4 })
const fmt = value => Number.isFinite(value) ? numberFormat.format(value) : '—'
const exact = value => Number.isFinite(value) ? String(value) : '—'
const makeId = () => crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])
const options = (items, selected) => Object.entries(items).map(([key, label]) =>
  `<option value="${escapeHtml(key)}"${key === selected ? ' selected' : ''}>${escapeHtml(label)}</option>`).join('')
const tag = (text, status) => `<span class="status-badge is-${status}">${escapeHtml(text)}</span>`
const state = {
  snapshot: null, metrics: {}, datasetError: '', loading: false, action: '',
  conditions: [],
  models: [], modelChoice: localModel, modelCheck: null, catalogStatus: '',
  intent: null, intentMode: '', intentError: '',
  pending: new Set(), unsupportedConfirmed: false,
  screen: null, screenError: '', resultTab: 'matched', selected: new Set(), impact: null,
  impactPrior: null, impactExplanation: null,
  checkingMonitor: null, monitorErrors: new Map(),
  dirty: false, sample: true, saved: restore('strategies'), monitors: restore('monitors')
}

const selectedModel = () => state.models.find(model => model.id === state.modelChoice)
const activeModel = () => {
  const model = selectedModel()
  return !state.modelCheck && model?.status === 'available' ? model : null
}
const metricLabel = metric => state.metrics[metric]?.label ?? metric
const isCategory = definition => definition?.type === 'category'
const operatorsFor = definition => isCategory(definition) ? { eq: operatorLabels.eq } : operatorLabels
const isBusy = () => state.loading || Boolean(state.action || state.checkingMonitor)
const messageOf = item => typeof item === 'string' ? item
  : item?.message ?? item?.reason ?? '条件需要修改'

function restore(key) {
  try {
    const value = JSON.parse(localStorage.getItem(`stocklens.${key}.v1`) ?? '[]')
    return Array.isArray(value) ? value.filter(item =>
      item && typeof item.id === 'string' && Array.isArray(item.conditions)) : []
  } catch {
    return []
  }
}

function persist(key, items) {
  try {
    localStorage.setItem(`stocklens.${key}.v1`, JSON.stringify(items))
    return true
  } catch {
    toast('当前浏览器无法保存数据。')
    return false
  }
}

let toastTimeout
function toast(message) {
  byId('toast').textContent = message
  clearTimeout(toastTimeout)
  toastTimeout = setTimeout(() => { byId('toast').textContent = '' }, 4300)
}

function showView(view) {
  for (const button of byId('workspace-tabs').querySelectorAll('[data-view]')) {
    const active = button.dataset.view === view
    button.classList.toggle('is-active', active)
    button.setAttribute('aria-pressed', active)
    byId(`${button.dataset.view}-view`).hidden = !active
  }
  renderCollections()
}

function markChanged() {
  state.dirty = true
  state.sample = false
  state.impactExplanation = null
  state.screenError = ''
  renderReadiness()
  renderResults()
}

function renderDataset() {
  const { snapshot, loading, datasetError } = state
  byId('dataset-refresh').disabled = isBusy()
  byId('dataset-status').textContent = loading ? '正在读取' : datasetError ? '读取失败' : '历史快照'
  byId('dataset-status').dataset.state = datasetError ? 'error' : loading ? 'loading' : 'ready'
  byId('dataset-status').classList.toggle('is-error', Boolean(datasetError))
  byId('dataset-meta').textContent = datasetError || (snapshot
    ? `${snapshot.asOf} · ${snapshot.stockCount} 只 A 股样本 · 非实时` : '')
  byId('dataset-scope').textContent = snapshot
    ? `${snapshot.scope?.market ?? '沪深 A 股'} · ${snapshot.stockCount} 只样本${snapshot.scope?.method ? ' · ' + snapshot.scope.method : ''}`
    : '目前无法读取数据范围'
  byId('dataset-description').textContent = snapshot?.description ?? ''
  const timezone = snapshot?.timezone === 'Asia/Shanghai' ? '北京时间' : snapshot?.timezone
  byId('dataset-as-of').textContent = snapshot
    ? [snapshot.asOf, timezone, '历史快照'].filter(Boolean).join(' · ') : '—'
  byId('dataset-captured-at').textContent = snapshot?.capturedAt ?? '—'
  byId('dataset-version').textContent = snapshot?.id ?? '—'
}

function setModelCatalog(models) {
  if (!Array.isArray(models)) return
  state.models = models.filter(model => model && typeof model.id === 'string' && model.id !== localModel &&
    typeof model.label === 'string' && Object.hasOwn(modelStatusLabels, model.status))
  if (!selectedModel()) {
    state.modelChoice = localModel
    state.modelCheck = null
  }
}

function renderModels() {
  const selector = byId('model-select')
  selector.innerHTML = `<option value="${localModel}">内置解析</option>` + state.models.map(model =>
    `<option value="${escapeHtml(model.id)}">${escapeHtml(model.label)} · ${modelStatusLabels[model.status]}</option>`).join('')
  selector.value = state.modelChoice
  const model = selectedModel()
  const button = byId('model-check')
  button.hidden = !model
  button.disabled = Boolean(state.modelCheck) || !runtime.checkModel
  const status = byId('model-status')
  status.dataset.state = ''
  if (state.modelCheck) {
    status.textContent = `正在检测 ${model.label} 的连接。当前使用内置解析。`
  } else if (model?.status === 'available') {
    status.textContent = `${model.label} 已通过连接检测，可用于 AI 辅助解析和解读。`
  } else if (model) {
    status.dataset.state = 'unavailable'
    const reason = model.status === 'unconfigured' ? '后端尚未配置该供应商的 API 密钥。'
      : Object.hasOwn(modelFailureMessages, model.reason) ? modelFailureMessages[model.reason] : ''
    status.textContent = `${model.label} ${modelStatusLabels[model.status]}。${reason}当前使用内置解析。`
  } else {
    status.textContent = ({
      loading: '正在读取在线模型列表，内置解析可直接使用。',
      failed: '暂时无法读取在线模型，内置解析可直接使用。'
    })[state.catalogStatus] ?? (state.models.length
      ? '当前使用内置解析。选择在线模型后会检查连接。'
      : '当前页面使用内置解析。连接 HTTPS 后端后可选择 OpenAI、Claude、DeepSeek 或豆包。')
  }
  byId('model-available-list').textContent = ['内置解析', ...state.models
    .filter(item => item.status === 'available' && item.id !== state.modelCheck?.id)
    .map(item => item.label)].join('、')
  renderReadiness()
  renderImpactAssistant()
}

let capabilityCheck
function refreshModelCatalog() {
  if (!runtime.capabilities || capabilityCheck) return
  state.catalogStatus = 'loading'
  capabilityCheck = runtime.capabilities()
    .then(result => {
      setModelCatalog(result?.llmModels)
      state.catalogStatus = ''
    })
    .catch(() => { state.catalogStatus = 'failed' })
    .finally(() => {
      capabilityCheck = null
      renderModels()
    })
  renderModels()
}

async function chooseModel(id) {
  if (id !== localModel && !state.models.some(model => model.id === id)) return
  state.modelChoice = id
  const check = id !== localModel && runtime.checkModel ? { id } : null
  state.modelCheck = check
  renderModels()
  if (!check) return
  try {
    const result = await runtime.checkModel(id)
    if (state.modelCheck !== check) return
    const { selected, llmModels } = result
    if (selected?.id !== id || !Object.hasOwn(modelStatusLabels, selected.status)) {
      throw new Error('模型检测结果无效')
    }
    const models = Array.isArray(llmModels) ? llmModels : state.models
    setModelCatalog(models.some(model => model.id === id)
      ? models.map(model => model.id === id ? { ...model, ...selected } : model)
      : [...models, selected])
  } catch {
    if (state.modelCheck !== check) return
    state.models = state.models.map(model => model.id === id
      ? { ...model, status: 'unavailable', reason: 'request_failed' }
      : model)
  } finally {
    if (state.modelCheck === check) {
      state.modelCheck = null
      renderModels()
    }
  }
}

async function loadDataset(initial = false) {
  if (isBusy()) return
  const previousId = state.snapshot?.id
  state.loading = true
  state.datasetError = ''
  state.screenError = ''
  renderDataset()
  renderReadiness()
  try {
    const { snapshot, metrics, defaultConditions, defaultResult, llmModels } =
      await (initial ? runtime.initialize() : runtime.refresh())
    if (!state.modelCheck) setModelCatalog(llmModels)
    if (!snapshot?.id || !snapshot.asOf || !snapshot.stockCount || !Object.keys(metrics ?? {}).length) {
      throw new Error('返回的数据缺少快照标识、样本数量或指标定义。')
    }
    state.snapshot = snapshot
    state.metrics = metrics
    if (state.sample && Array.isArray(defaultConditions)) state.conditions = structuredClone(defaultConditions)
    if (previousId && previousId !== snapshot.id) {
      state.screen = null
      state.impact = null
      state.impactPrior = null
      state.impactExplanation = null
      state.selected.clear()
    }
    const initialResult = defaultResult?.result ?? defaultResult
    if (state.sample && initialResult?.ok) {
      state.screen = initialResult
      state.resultTab = preferredResultTab(initialResult)
    }
  } catch (error) {
    state.snapshot = null
    state.screen = null
    state.impact = null
    state.impactPrior = null
    state.impactExplanation = null
    state.selected.clear()
    state.datasetError = error.name === 'TimeoutError' ? '读取超时，请重试。' : error.message || '无法访问数据文件。'
  } finally {
    state.loading = false
    renderDataset()
    renderConditions()
    renderCollections()
    renderResults()
    renderModels()
  }
  if (state.snapshot) refreshModelCatalog()
  if (initial && state.snapshot) {
    if (!state.screen) await executeScreen()
    else if (runtime.warmup) void runtime.warmup().catch(() => {})
  }
  if (!initial && state.snapshot) toast('数据已重新读取，可以运行筛选。')
}

function renderIntent() {
  const status = byId('intent-status')
  const intent = state.intent
  const box = byId('intent-clarifications')
  byId('intent-mode').textContent = ({
    llm: '本次使用 AI 辅助理解意图。请确认需要采用的筛选口径。',
    fallback: 'AI 辅助未完成，本次已切换到内置解析。',
    local: '本次由内置解析处理。'
  })[state.intentMode] ?? ''
  status.className = 'intent-status'
  box.innerHTML = ''
  if (state.action === 'parse') {
    status.textContent = '正在解析意图。首次运行可能需要几秒。'
    return
  }
  if (state.intentError) {
    status.classList.add('inline-alert', 'is-error')
    status.textContent = state.intentError
  }
  if (!intent) return
  if (intent.compliance?.blocked) {
    status.classList.add('inline-alert', 'is-error')
    if (!state.intentError) {
      status.textContent = intent.compliance.flags?.map(flag => flag.message).filter(Boolean).join('；') ||
        '请改用可核查的筛选指标。产品仅支持研究筛选。'
    }
    return
  }
  const questions = intent.clarifications.filter(question => state.pending.has(question.id))
  if (!state.intentError) {
    status.textContent = questions.length
      ? `有 ${questions.length} 项含义待确认。请选一个口径，也可跳过该项。`
      : state.conditions.length ? '条件已整理，可在右侧调整后运行。' : '请填写明确阈值，或在右侧手动添加条件。'
  }
  box.innerHTML = questions.map(question => `
    <div class="clarification-card">
      <p><strong>${escapeHtml(question.phrase)}</strong> · ${escapeHtml(question.question)}</p>
      ${question.semanticHint ? `<p class="muted">${escapeHtml(question.semanticHint)}</p>`
        : question.model?.example ? `<p class="muted">模型参考表达「${escapeHtml(question.model.example)}」</p>` : ''}
      <div class="clarification-options">${question.options.map((option, index) =>
        `<button type="button" class="chip" data-question="${escapeHtml(question.id)}" data-choice="${index}">${escapeHtml(option.label)}</button>`).join('')}
        <button type="button" class="text-button" data-question="${escapeHtml(question.id)}" data-choice="skip">跳过</button>
      </div>
    </div>`).join('')
  if (intent.unsupported.length) {
    const parts = intent.unsupported.map(item => escapeHtml(
      typeof item === 'string' ? item : item.message ?? item.reason ?? item.phrase
    )).join('；')
    box.insertAdjacentHTML('beforeend', `<div class="inline-alert is-warning">未转换的意图：${parts}
      <label class="check-label">
        <input type="checkbox" id="confirm-unsupported"${state.unsupportedConfirmed ? ' checked' : ''}>
        确认仅按右侧条件运行
      </label>
    </div>`)
  }
}

async function applyIntent(text, useLLM) {
  const model = useLLM ? activeModel() : null
  if (!state.snapshot || isBusy() || (useLLM && !model)) return
  state.action = 'parse'
  state.intentMode = ''
  state.intentError = ''
  renderIntent()
  renderDataset()
  renderReadiness()
  try {
    const intent = await runtime.parseIntent(text, model?.id)
    if (useLLM) state.intentMode = intent.intentMode ?? 'local'
    state.conditions = intent.compliance?.blocked ? [] : intent.conditions.map(condition => ({ ...condition }))
    state.intent = intent
    state.pending = new Set(intent.clarifications.map(question => question.id))
    state.unsupportedConfirmed = false
    markChanged()
  } catch (error) {
    state.intentError = `解析失败：${messageOf(error)}。请重试，原筛选条件仍可查看。`
  } finally {
    state.action = ''
    renderIntent()
    renderDataset()
    renderConditions()
  }
}

function renderConditions() {
  const labels = Object.fromEntries(Object.entries(state.metrics).map(([id, definition]) => [id, definition.label]))
  const hasMetrics = Object.keys(labels).length > 0
  byId('conditions-list').innerHTML = hasMetrics && state.conditions.length ? state.conditions.map(rule => {
    const definition = state.metrics[rule.metric]
    const category = isCategory(definition)
    const choices = category ? Object.fromEntries(definition.options.map(value => [value, value])) : null
    return `
    <div class="condition-row" data-rule="${escapeHtml(rule.id)}">
      <label class="field-control"><span>指标</span>
        <select data-field="metric" aria-label="指标">${options(labels, rule.metric)}</select>
      </label>
      <label class="field-control"><span>比较</span>
        <select data-field="operator" aria-label="比较运算符">${options(operatorsFor(definition), rule.operator)}</select>
      </label>
      <label class="field-control condition-threshold">
        ${category
          ? `<span>行业类别</span><select data-field="threshold" aria-label="行业类别">
              <option value="">请选择行业</option>${options(choices, rule.threshold)}</select>`
          : `<span>阈值 · ${escapeHtml(definition?.unit)}</span>
             <input data-field="threshold" type="number" step="any" value="${escapeHtml(rule.threshold)}" aria-label="阈值">`}
      </label>
      <button type="button" class="icon-button condition-remove" data-remove="${escapeHtml(rule.id)}" title="删除条件" aria-label="删除条件">×</button>
    </div>`
  }).join('') : `<div class="empty-state">${hasMetrics ? '解析一句选股意图，或手动添加条件。' : '读取指标定义后可编辑条件。'}</div>`
  renderReadiness()
}

function conditionIssues(conditions) {
  if (conditions.length > 30) return ['最多可设置 30 条筛选条件。']
  const issues = []
  const bounds = new Map()
  const categories = new Map()
  for (const condition of conditions) {
    const { metric, operator, threshold } = condition
    const definition = state.metrics[metric]
    if (!definition || !Object.hasOwn(operatorsFor(definition), operator)) {
      issues.push('请检查条件的指标和比较符。')
      continue
    }
    if (isCategory(definition)) {
      if (!definition.options.includes(threshold)) {
        issues.push(`请为${definition.label}选择一个可用类别。`)
        continue
      }
      const first = categories.get(metric)
      if (first && first !== threshold) issues.push(`${definition.label}无法同时为${first}和${threshold}。`)
      else categories.set(metric, threshold)
      continue
    }
    if (!Number.isFinite(threshold) || threshold < (definition.min ?? -Infinity)) {
      issues.push(`请为${definition.label}输入可用的${definition.unit}数值${definition.min === undefined ? '' : `，最小值为 ${definition.min}`}。`)
      continue
    }
    const interval = bounds.get(metric) ?? {}
    const { lower, upper } = interval
    if (['eq', 'gt', 'gte'].includes(operator) &&
      (!lower || threshold > lower.threshold || (threshold === lower.threshold && operator === 'gt'))) {
      interval.lower = condition
    }
    if (['eq', 'lt', 'lte'].includes(operator) &&
      (!upper || threshold < upper.threshold || (threshold === upper.threshold && operator === 'lt'))) {
      interval.upper = condition
    }
    bounds.set(metric, interval)
  }
  for (const [metric, { lower, upper }] of bounds) {
    if (lower && upper && (lower.threshold > upper.threshold ||
      (lower.threshold === upper.threshold && (lower.operator === 'gt' || upper.operator === 'lt')))) {
      issues.push(`${metricLabel(metric)} ${operatorLabels[lower.operator]} ${lower.threshold} 与 ${operatorLabels[upper.operator]} ${upper.threshold} 无法同时满足。`)
    }
  }
  return issues
}

function renderReadiness() {
  const issues = state.snapshot ? conditionIssues(state.conditions) : []
  const blocked = state.intent?.compliance?.blocked || state.pending.size ||
    Boolean(state.intent?.unsupported.length && !state.unsupportedConfirmed)
  const editable = Boolean(state.snapshot && !isBusy())
  const enabled = editable && !issues.length && state.conditions.length > 0 && !blocked
  byId('intent-submit').disabled = !editable
  const showAiIntent = Boolean(state.snapshot && activeModel())
  byId('intent-ai-submit').hidden = !showAiIntent
  byId('intent-ai-submit').disabled = !editable || !showAiIntent
  byId('intent-ai-scope').hidden = !showAiIntent
  byId('intent-input').readOnly = state.action === 'parse'
  byId('intent-form').setAttribute('aria-busy', String(state.action === 'parse'))
  byId('condition-add').disabled = !editable || state.conditions.length >= 30
  for (const control of byId('conditions-list').querySelectorAll('select, input, button')) control.disabled = !editable
  byId('run-screen').disabled = !enabled
  byId('run-screen').setAttribute('aria-busy', String(state.action === 'screen'))
  byId('save-strategy').disabled = !enabled
  byId('monitor-create').disabled = !enabled
  const alert = byId('conditions-alert')
  alert.className = 'conditions-alert'
  let message = '满足所有条件才入选。'
  if (state.sample) message = '当前为示例条件，可直接编辑或解析新意图。'
  if (state.pending.size) message = '请先确认左侧的模糊意图。'
  if (state.intent?.unsupported.length && !state.unsupportedConfirmed) message = '请先确认如何处理未转换的意图。'
  if (state.intent?.compliance?.blocked) message = '请修改选股意图并重新解析。'
  if (issues.length && state.conditions.length) {
    alert.classList.add('inline-alert', 'is-error')
    message = issues.join('；')
  }
  alert.textContent = message
  return enabled ? state.conditions : null
}

function preferredResultTab(result) {
  return result.counts?.matched ? 'matched' : result.counts?.unknown ? 'unknown' : 'excluded'
}

async function executeScreen() {
  const rules = renderReadiness()
  if (!rules) return
  const previous = state.screen
  const snapshotId = state.snapshot.id
  state.action = 'screen'
  state.impactExplanation = null
  state.screenError = ''
  renderDataset()
  renderReadiness()
  renderResults()
  try {
    const { result, impact } = await runtime.runScreen(
      structuredClone(rules), previous?.ok ? previous.conditions : null, snapshotId
    )
    if (!result.ok) throw new Error(messageOf(result.error))
    if (result.snapshotKey !== snapshotId) throw new Error('数据快照版本已改变，请重新读取数据')
    state.impact = impact?.baseline ? impact : null
    state.impactPrior = state.impact ? previous?.conditions : null
    state.screen = result
    state.dirty = false
    state.resultTab = preferredResultTab(result)
  } catch (error) {
    state.screenError = `运行筛选失败：${messageOf(error)}。`
  } finally {
    state.action = ''
    renderDataset()
    renderReadiness()
    renderResults()
  }
}

function renderResults() {
  const result = state.screen
  const selected = state.selected
  const compare = byId('compare-open')
  byId('compare-count').textContent = selected.size
  compare.disabled = selected.size < 2 || !result?.ok
  const empty = byId('result-empty')
  const resultTabs = byId('result-tabs')

  for (const button of resultTabs.querySelectorAll('[data-result]')) {
    const tab = button.dataset.result
    const active = tab === state.resultTab
    button.classList.toggle('is-active', active)
    button.setAttribute('aria-pressed', active)
    button.replaceChildren()
    const dot = document.createElement('span')
    dot.className = `tab-dot is-${{ matched: 'pass', excluded: 'fail', unknown: 'unknown' }[tab]}`
    dot.setAttribute('aria-hidden', 'true')
    button.append(dot, `${resultLabels[tab]}${result?.ok ? ' ' + result.counts[tab] : ''}`)
  }

  byId('result-head').innerHTML = ''
  byId('result-body').innerHTML = ''
  empty.hidden = false
  const summary = byId('result-summary')
  const impact = byId('impact-summary')
  impact.textContent = ''
  renderImpactAssistant()
  const running = state.action === 'screen'
  const activity = running ? '正在运行筛选。' : state.screenError
  if (!result?.ok) {
    summary.textContent = activity || '等待运行筛选'
    empty.textContent = state.datasetError || (state.screenError
      ? '请重新运行筛选。' : '运行筛选后可查看逐股依据和原始数据口径。')
    return
  }
  summary.textContent = activity ? `${activity}下方仍显示上次运行结果。` : state.dirty
    ? '条件已编辑，下方仍显示上次运行结果。'
    : `${result.counts.total} 只股票 · ${result.asOf} 数据快照 · 全部条件取交集`
  const delta = state.impact
  if (delta && !state.dirty && !activity) {
    const added = (delta.added ?? []).map(item => item.name ?? item.symbol ?? item)
    const removed = (delta.removed ?? []).map(item => item.name ?? item.symbol ?? item)
    impact.textContent = added.length || removed.length
      ? `与上次筛选相比，新增 ${added.length} 只${added.length ? '（' + added.join('、') + '）' : ''}，移出 ${removed.length} 只${removed.length ? '（' + removed.join('、') + '）' : ''}。`
      : '与上次筛选相比，入选名单无变化。'
    const changes = (delta.changes ?? []).filter(item => item.from !== 'matched' && item.to !== 'matched')
    if (changes.length) impact.textContent += changes.map(item =>
      `${item.name ?? item.symbol}由${resultLabels[item.from]}变为${resultLabels[item.to]}`).join('，') + '。'
  }
  const rows = result.rows.filter(row => row.status === state.resultTab)
  const shownMetrics = [...new Set(result.rows[0]?.rules.map(rule => rule.condition.metric))].slice(0, 3)
  byId('result-head').innerHTML = `<tr><th scope="col"><span class="sr-only">对比选择</span></th><th scope="col">股票</th>
    ${shownMetrics.map(metric => `<th scope="col">${escapeHtml(metricLabel(metric))}</th>`).join('')}
    <th scope="col">筛选依据</th><th scope="col">证据</th></tr>`
  byId('result-body').innerHTML = rows.map(row => {
    const relevant = row.rules.filter(rule => rule.status === (row.status === 'matched' ? 'pass' : row.status === 'excluded' ? 'fail' : 'unknown'))
    const hint = [...new Set(relevant.map(rule => metricLabel(rule.condition.metric)))].join('、')
    return `<tr>
      <td><input type="checkbox" data-stock-select="${escapeHtml(row.symbol)}" aria-label="选择${escapeHtml(row.name)}进行对比"${selected.has(row.symbol) ? ' checked' : ''}></td>
      <td><button type="button" class="stock-link" data-stock="${escapeHtml(row.symbol)}">${escapeHtml(row.name)}</button>
        <span class="stock-code">${escapeHtml(row.symbol)}${row.industry ? ' · ' + escapeHtml(row.industry) : ''}</span></td>
      ${shownMetrics.map(metric => {
        const matching = row.rules.filter(rule => rule.condition.metric === metric)
        const record = matching.find(rule => rule.status !== 'unknown')?.evidence
        return `<td class="metric-value">${escapeHtml(formatEvidence(metric, record))}</td>`
      }).join('')}
      <td class="row-reason">${tag(row.status === 'matched' ? '通过' : resultLabels[row.status], { matched: 'pass', excluded: 'fail', unknown: 'unknown' }[row.status])}
        <span>${escapeHtml(row.status === 'matched' ? `通过 ${row.rules.length} 项条件` : hint)}</span></td>
      <td><button type="button" class="text-button" data-stock="${escapeHtml(row.symbol)}">查看依据 <span aria-hidden="true">↗</span></button></td>
    </tr>`
  }).join('')
  empty.hidden = rows.length > 0
  empty.textContent = `当前条件下暂无${resultLabels[state.resultTab]}样本。`
}

function formatCondition(rule) {
  return `${metricLabel(rule.metric)} ${operatorLabels[rule.operator]} ${formatEvidence(rule.metric, {
    value: rule.threshold, unit: state.metrics[rule.metric]?.unit
  }, true)}`
}

function formatEvidence(metric, evidence, precise = false) {
  if (isCategory(state.metrics[metric])) {
    return typeof evidence?.value === 'string' && evidence.value ? evidence.value : '—'
  }
  if (!Number.isFinite(evidence?.value)) return '—'
  const value = (precise ? exact : fmt)(evidence.value)
  return evidence.unit ? `${value} ${evidence.unit}` : value
}

function displaySource(evidence, source) {
  const sourceObject = source && typeof source === 'object' ? source : {}
  const candidate = evidence?.url ?? evidence?.sourceUrl ?? sourceObject.url ??
    sourceObject.href ?? (typeof source === 'string' ? source : evidence?.source)
  let url
  try {
    const parsed = new URL(candidate)
    if (['http:', 'https:'].includes(parsed.protocol)) url = parsed.href
  } catch {}
  const label = sourceObject.name ?? sourceObject.title ?? sourceObject.provider ??
    evidence?.provider ?? (url ? '查看原始来源' : evidence?.source ?? '来源未提供')
  return url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(label)} ↗</a>` : escapeHtml(label)
}

function provenance(evidence, primary) {
  const ids = Array.isArray(evidence?.sourceIds) ? evidence.sourceIds.filter(id => typeof id === 'string') : []
  if (ids.length < 2) return displaySource(evidence, primary)
  return ids.map(id => displaySource(null, state.screen.sources?.[id])).join('<br>')
}

function detail(stockSymbol) {
  const row = state.screen?.rows.find(stock => stock.symbol === stockSymbol)
  if (!row) return
  byId('details-content').innerHTML = `
    <div class="detail-stock"><h3>${escapeHtml(row.name)} <span class="muted">${escapeHtml(row.symbol)}</span></h3>
      <p>${resultLabels[row.status]} · 数据快照 ${escapeHtml(state.screen.asOf)}</p></div>
    ${activeModel() ? `<section class="stock-assistant">
      <button type="button" class="text-button" data-explain-stock="${escapeHtml(row.symbol)}" aria-describedby="stock-ai-scope">用 AI 解读筛选依据</button>
      <p id="stock-ai-scope" class="assistant-scope">服务会根据该股票、已运行的条件和快照版本核对筛选依据，相关证据片段可能发送给已配置的模型。</p>
      <div id="stock-ai-output" class="assistant-output" role="status"></div>
    </section>` : ''}
    ${row.rules.map(({ condition, status, reason, reasonCode, evidence, source: directSource }) => {
      const source = directSource ?? state.screen.sources?.[evidence?.source]
      const raw = evidence?.raw
      const rawText = raw == null ? '' : typeof raw === 'object' ? JSON.stringify(raw, null, 2) : String(raw)
      const shown = formatEvidence(condition.metric, evidence, true)
      const reasons = { pass: '原始字段通过条件', fail: '原始字段未达到阈值', unknown: '此条件缺少可用证据' }
      return `<section class="evidence-card">
        <div class="evidence-heading"><strong>${escapeHtml(formatCondition(condition))}</strong> ${tag({pass:'通过',fail:'未通过',unknown:'无法判定'}[status], status)}</div>
        <p>${escapeHtml(typeof reason === 'string' ? reason : reasons[status])}</p>
        <dl class="evidence-grid">
          <div><dt>字段值</dt><dd>${escapeHtml(shown)}</dd></div>
          <div><dt>数据时点</dt><dd>${escapeHtml(evidence?.asOf ?? '—')}</dd></div>
          <div><dt>字段</dt><dd>${escapeHtml(evidence?.field ?? '—')}</dd></div>
          <div><dt>来源</dt><dd>${provenance(evidence, source)}</dd></div>
          ${source?.section ? `<div><dt>原文位置</dt><dd>${escapeHtml(source.section)}</dd></div>` : ''}
          <div><dt>口径</dt><dd>${escapeHtml(evidence?.method ?? evidence?.definition ?? evidence?.note ?? state.metrics[condition.metric]?.description ?? '—')}</dd></div>
          ${evidence?.availableAt ? `<div><dt>公开可用日期</dt><dd>${escapeHtml(evidence.availableAt)}</dd></div>` : ''}
        </dl>
        ${rawText ? `<details class="raw-evidence"><summary>展开原始字段与计算输入</summary><pre>${escapeHtml(rawText)}</pre></details>` : ''}
        ${status === 'unknown' && reasonCode ? `<p class="muted">状态码 ${escapeHtml(reasonCode)}</p>` : ''}
      </section>`
    }).join('')}`
  byId('details-dialog').showModal()
}

function explainPayload(screen, question, modelId) {
  return {
    question, modelId, snapshotId: screen.snapshotKey,
    conditions: evidenceConditions(screen.conditions)
  }
}

function evidenceConditions(conditions) {
  return conditions.map(({ id, metric, operator, threshold }) => ({ id, metric, operator, threshold }))
}

function renderAssistantOutput(target, entry) {
  if (!entry || entry.loading || entry.error) {
    target.textContent = entry?.loading ? '正在整理筛选依据…' : entry?.error ?? ''
    return
  }
  const mode = ({
    llm: 'AI 辅助解读',
    fallback: 'AI 解读未完成，以下为筛选引擎整理的依据',
    local: '筛选引擎整理的依据'
  })[entry.mode] ?? '筛选依据'
  const facts = Array.isArray(entry.facts) ? entry.facts.filter(fact => typeof fact?.text === 'string') : []
  target.innerHTML = `<p class="assistant-mode">${escapeHtml(mode)}</p>
    <p>${escapeHtml(entry.explanation)}</p>
    ${facts.length ? `<details><summary>查看解读引用的证据</summary><ul>
      ${facts.map(fact => `<li>${escapeHtml(fact.text)}</li>`).join('')}
    </ul></details>` : ''}`
}

function renderImpactAssistant() {
  const section = byId('impact-assistant')
  section.hidden = !activeModel() || !state.impact?.changed || !state.impactPrior ||
    state.dirty || state.loading || Boolean(state.action === 'screen' || state.screenError)
  byId('impact-ai').disabled = Boolean(state.impactExplanation?.loading)
  renderAssistantOutput(byId('impact-ai-output'), state.impactExplanation)
}

async function explainImpact() {
  const model = activeModel()
  if (!model || byId('impact-assistant').hidden || state.impactExplanation?.loading) return
  const request = { loading: true }
  state.impactExplanation = request
  renderImpactAssistant()
  const payload = {
    ...explainPayload(state.screen, '与上次筛选相比，哪些股票的筛选状态改变了，依据是什么？', model.id),
    previousConditions: evidenceConditions(state.impactPrior)
  }
  try {
    const explanation = await runtime.explainEvidence(payload)
    if (state.impactExplanation === request) state.impactExplanation = explanation
  } catch (error) {
    if (state.impactExplanation === request) state.impactExplanation = {
      error: `暂时无法解读：${messageOf(error)} 上方仍可查看筛选引擎的名单变化。`
    }
  } finally {
    renderImpactAssistant()
  }
}

async function explainStock(button) {
  const stockId = button.dataset.explainStock
  const screen = state.screen
  const row = screen?.rows.find(item => item.symbol === stockId)
  const model = activeModel()
  if (!model || !row || button.disabled) return
  const questions = {
    matched: '这只股票为什么入选？',
    excluded: '这只股票为什么被排除？',
    unknown: '这只股票为什么无法判定？'
  }
  const target = byId('stock-ai-output')
  button.disabled = true
  renderAssistantOutput(target, { loading: true })
  try {
    const explanation = await runtime.explainEvidence({
      ...explainPayload(screen, questions[row.status], model.id), stockId
    })
    if (screen === state.screen) renderAssistantOutput(target, explanation)
  } catch (error) {
    if (screen === state.screen) renderAssistantOutput(target, {
      error: `暂时无法解读：${messageOf(error)} 下方仍可逐项查看原始筛选依据。`
    })
  } finally {
    button.disabled = false
  }
}

function compareStocks() {
  const rows = state.screen?.rows.filter(row => state.selected.has(row.symbol)) ?? []
  if (rows.length < 2) return
  const ruleMetrics = [...new Set(rows[0].rules.map(rule => rule.condition.metric))]
  const table = (label, values) => `<tr><th scope="row">${escapeHtml(label)}</th>${values.map(value => `<td>${value}</td>`).join('')}</tr>`
  byId('compare-content').innerHTML = `<p class="muted">按上次筛选的字段并列比较。数值时点见各股票详情。</p>
    <div class="table-scroll"><table class="key-value-table"><thead><tr><th scope="col">指标</th>
      ${rows.map(row => `<th scope="col">${escapeHtml(row.name)} <span class="muted">${escapeHtml(row.symbol)}</span></th>`).join('')}
    </tr></thead><tbody>
      ${table('结果', rows.map(row => resultLabels[row.status]))}
      ${ruleMetrics.map(metric => table(metricLabel(metric), rows.map(row => {
        const rule = row.rules.find(item => item.condition.metric === metric && item.status !== 'unknown')
        return rule ? escapeHtml(formatEvidence(metric, rule.evidence)) : '无法判定'
      }))).join('')}
    </tbody></table></div>`
  byId('compare-dialog').showModal()
}

function renderCollections() {
  const renderCard = (item, monitor) => `<article class="collection-card">
    <div><h3>${escapeHtml(item.name)}</h3>
      <p class="muted">${escapeHtml(item.conditions.map(formatCondition).join(' · '))}</p>
      ${monitor && state.monitorErrors.has(item.id) ? `<p class="inline-alert is-error">${escapeHtml(state.monitorErrors.get(item.id))}</p>` : ''}
      ${monitor ? `<p>${escapeHtml(item.summary ?? '等待手动检查。')}</p>` : ''}
    </div>
    <div class="action-group">
      ${monitor ? `<button class="button button-primary" data-check="${escapeHtml(item.id)}"${state.checkingMonitor ? ' disabled' : ''}>${state.checkingMonitor === item.id ? '正在检查' : '立即检查'}</button>` : ''}
      <button class="button button-secondary" data-open="${escapeHtml(item.id)}">载入条件</button>
      <button class="button button-quiet" data-delete="${escapeHtml(item.id)}">删除</button>
    </div>
  </article>`
  byId('saved-list').innerHTML = state.saved.map(item => renderCard(item, false)).join('') ||
    '<div class="panel empty-state">在工作台保存一组条件后，策略会显示在这里。</div>'
  byId('monitor-list').innerHTML = state.monitors.map(item => renderCard(item, true)).join('') ||
    '<div class="panel empty-state">在工作台把一组条件转为监控后，可在此手动检查。</div>'
}

function storeStrategy(monitor) {
  const conditions = renderReadiness()
  if (!conditions) return
  const key = monitor ? 'monitors' : 'saved'
  const item = {
    id: makeId(),
    name: `${monitor ? '监控' : '策略'} · ${[...new Set(conditions.map(condition => metricLabel(condition.metric)))].join('、')}`,
    conditions: structuredClone(conditions)
  }
  const items = [item, ...state[key]]
  if (!persist(monitor ? key : 'strategies', items)) return
  state[key] = items
  showView(monitor ? 'monitor' : 'saved')
  toast(monitor ? '已添加手动监控任务。' : '策略已保存到当前浏览器。')
}

async function checkMonitor(item) {
  if (isBusy()) return
  state.checkingMonitor = item.id
  state.monitorErrors.delete(item.id)
  renderCollections()
  renderDataset()
  renderReadiness()
  try {
    const { result } = await runtime.checkMonitor(structuredClone(item.conditions))
    if (!result.ok) throw new Error(messageOf(result.error))
    const matched = Object.fromEntries(result.rows.filter(row => row.status === 'matched').map(row => [row.symbol, row.name]))
    let summary = `快照 ${result.asOf} · 入选 ${result.counts.matched}，排除 ${result.counts.excluded}，无法判定 ${result.counts.unknown}。`
    if (item.baseline) {
      const added = Object.keys(matched).filter(symbol => !Object.hasOwn(item.baseline, symbol))
      const removed = Object.keys(item.baseline).filter(symbol => !Object.hasOwn(matched, symbol))
      const sameVersion = item.snapshotId && item.snapshotId === result.snapshotKey
      if (sameVersion) summary += ' 与上次检查使用同一快照版本。'
      else if (item.snapshotId && item.asOf === result.asOf) summary += ' 交易日相同，快照版本已更新。'
      summary += added.length || removed.length ? ` 新增 ${added.length}，移出 ${removed.length}。` : ' 入选名单未变。'
      if (added.length) summary += ` 新增 ${added.map(symbol => matched[symbol]).join('、')}。`
      if (removed.length) summary += ` 移出 ${removed.map(symbol => item.baseline[symbol]).join('、')}。`
    }
    if (!state.monitors.some(monitor => monitor.id === item.id)) return
    const updated = state.monitors.map(monitor => monitor.id === item.id
      ? { ...monitor, baseline: matched, asOf: result.asOf, snapshotId: result.snapshotKey, summary } : monitor)
    if (persist('monitors', updated)) state.monitors = updated
  } catch (error) {
    state.monitorErrors.set(item.id, `检查失败：${messageOf(error)}。请重试。${item.summary ? '下方为上次成功结果。' : ''}`)
  } finally {
    state.checkingMonitor = null
    renderCollections()
    renderDataset()
    renderReadiness()
  }
}

byId('model-select').addEventListener('change', event => void chooseModel(event.target.value))
byId('model-check').addEventListener('click', () => void chooseModel(state.modelChoice))
byId('intent-form').addEventListener('submit', event => {
  event.preventDefault()
  void applyIntent(byId('intent-input').value, event.submitter?.id === 'intent-ai-submit')
})
byId('intent-examples').addEventListener('click', event => {
  const value = event.target.closest('[data-intent]')?.dataset.intent
  if (value && !isBusy()) {
    byId('intent-input').value = value
    byId('intent-input').focus()
  }
})
byId('intent-clarifications').addEventListener('click', event => {
  const control = event.target.closest('[data-question]')
  if (!control || isBusy()) return
  const question = state.intent.clarifications.find(item => item.id === control.dataset.question)
  if (!question || !state.pending.has(question.id)) return
  const choice = question.options[Number(control.dataset.choice)]
  if (choice) state.conditions.push(...choice.conditions.map(rule => ({ ...rule, id: makeId() })))
  state.pending.delete(question.id)
  markChanged()
  renderConditions()
  renderIntent()
})
byId('intent-clarifications').addEventListener('change', event => {
  if (event.target.id === 'confirm-unsupported' && !isBusy()) {
    state.unsupportedConfirmed = event.target.checked
    renderReadiness()
  }
})
byId('conditions-list').addEventListener('input', event => {
  if (isBusy()) return
  const rule = state.conditions.find(item => item.id === event.target.closest('[data-rule]')?.dataset.rule)
  if (!rule) return
  const field = event.target.dataset.field
  if (!['metric', 'operator', 'threshold'].includes(field)) return
  const previousCategory = isCategory(state.metrics[rule.metric])
  if (field === 'metric') {
    rule.metric = event.target.value
    const nextCategory = isCategory(state.metrics[rule.metric])
    if (previousCategory !== nextCategory) {
      rule.operator = nextCategory ? 'eq' : 'gte'
      rule.threshold = ''
    }
  } else {
    rule[field] = field === 'threshold' && !previousCategory && event.target.value !== ''
      ? event.target.valueAsNumber : event.target.value
  }
  rule.origin = 'manual'
  markChanged()
  if (field === 'metric') renderConditions()
})
byId('conditions-list').addEventListener('click', event => {
  const id = event.target.closest('[data-remove]')?.dataset.remove
  if (!id || isBusy()) return
  state.conditions = state.conditions.filter(rule => rule.id !== id)
  markChanged()
  renderConditions()
})
byId('condition-add').addEventListener('click', () => {
  if (!state.snapshot || isBusy() || state.conditions.length >= 30) return
  const metric = Object.keys(state.metrics)[0]
  const operator = isCategory(state.metrics[metric]) ? 'eq' : 'gte'
  state.conditions.push({ id: makeId(), metric, operator, threshold: '', origin: 'manual' })
  markChanged()
  renderConditions()
  byId('conditions-list').querySelector('.condition-row:last-child [data-field="threshold"]')?.focus()
})
byId('workspace-tabs').addEventListener('click', event => {
  const view = event.target.closest('[data-view]')?.dataset.view
  if (view) showView(view)
})
byId('result-tabs').addEventListener('click', event => {
  const tab = event.target.closest('[data-result]')?.dataset.result
  if (tab) {
    state.resultTab = tab
    renderResults()
  }
})
byId('result-body').addEventListener('click', event => {
  const symbol = event.target.closest('[data-stock]')?.dataset.stock
  if (symbol) detail(symbol)
})
byId('result-body').addEventListener('change', event => {
  const symbol = event.target.dataset.stockSelect
  if (!symbol) return
  if (!event.target.checked) state.selected.delete(symbol)
  else if (state.selected.size >= 4) toast('最多可同时比较 4 只股票。')
  else state.selected.add(symbol)
  renderResults()
  byId('result-body').querySelector(`[data-stock-select="${CSS.escape(symbol)}"]`)?.focus()
})
for (const [list, key] of [['saved-list', 'saved'], ['monitor-list', 'monitors']]) {
  byId(list).addEventListener('click', event => {
    const button = event.target.closest('button')
    if (!button) return
    const { open, check, delete: remove } = button.dataset
    const item = state[key].find(candidate => candidate.id === (open ?? check ?? remove))
    if (!item) return
    if (check) void checkMonitor(item)
    if (remove) {
      const next = state[key].filter(candidate => candidate.id !== remove)
      if (persist(key === 'saved' ? 'strategies' : key, next)) state[key] = next
      state.monitorErrors.delete(remove)
      renderCollections()
    }
    if (open && !isBusy()) {
      state.intent = null
      state.intentMode = ''
      state.intentError = ''
      state.pending.clear()
      byId('intent-input').value = ''
      state.conditions = structuredClone(item.conditions)
      markChanged()
      renderConditions()
      renderIntent()
      showView('screen')
    }
  })
}
byId('dataset-refresh').addEventListener('click', () => void loadDataset())
byId('dataset-open').addEventListener('click', () => byId('dataset-dialog').showModal())
byId('dataset-close').addEventListener('click', () => byId('dataset-dialog').close())
byId('run-screen').addEventListener('click', executeScreen)
byId('save-strategy').addEventListener('click', () => storeStrategy(false))
byId('monitor-create').addEventListener('click', () => storeStrategy(true))
byId('compare-open').addEventListener('click', compareStocks)
byId('compare-close').addEventListener('click', () => byId('compare-dialog').close())
byId('details-close').addEventListener('click', () => byId('details-dialog').close())
byId('details-content').addEventListener('click', event => {
  const button = event.target.closest('[data-explain-stock]')
  if (button) void explainStock(button)
})
byId('impact-ai').addEventListener('click', () => void explainImpact())

renderConditions()
renderCollections()
void loadDataset(true)
