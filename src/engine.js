import { METRICS, validateConditions } from './intent.js';

const MARKET_DATE = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

const DAY_MS = 86_400_000;
const FINANCIAL_METRICS = new Set(['revenueGrowth', 'profitGrowth', 'roe']);
const COUNTS = { matched: 0, excluded: 0, unknown: 0, total: 0 };

const TESTS = {
  gt: (actual, threshold) => actual > threshold,
  gte: (actual, threshold) => actual >= threshold,
  lt: (actual, threshold) => actual < threshold,
  lte: (actual, threshold) => actual <= threshold,
  eq: (actual, threshold) => actual === threshold,
};

const DATA_REASONS = {
  missing: ['missing', '缺少该条件所需的数据。'],
  stale: ['stale', '数据已超过该条件允许的时效。'],
  conflict: ['conflict', '数据源之间存在尚未解决的冲突。'],
  error: ['source-error', '数据源调用失败。'],
  failed: ['source-error', '数据源调用失败。'],
  unavailable: ['source-error', '数据源暂不可用。'],
  invalid: ['untraceable', '数据未通过完整性校验。'],
};

function dateNumber(date) {
  if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return NaN;
  const timestamp = Date.parse(date);
  return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 10) === date
    ? timestamp
    : NaN;
}

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isText(value) {
  return typeof value === 'string' && value.trim() !== '';
}

function isSourceUrl(value) {
  if (!isText(value)) return false;
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password;
  } catch {
    return false;
  }
}

export function inspectSnapshot(snapshot, { asOf = MARKET_DATE.format(new Date()) } = {}) {
  if (!isRecord(snapshot)) {
    return { ok: false, code: 'snapshot-missing', error: '尚未载入数据快照。' };
  }
  if (snapshot.status && snapshot.status !== 'ok') {
    return {
      ok: false,
      code: 'snapshot-error',
      error: isText(snapshot.reason) ? snapshot.reason : '快照来源异常，暂无法执行筛选。',
    };
  }

  const dataDate = dateNumber(snapshot.asOf);
  const evaluationDate = dateNumber(asOf);
  if (!Number.isFinite(dataDate) || !Number.isFinite(evaluationDate)) {
    return { ok: false, code: 'invalid-date', error: '快照或核验日期无效。' };
  }
  if (dataDate > evaluationDate) {
    return { ok: false, code: 'snapshot-future', error: '快照晚于核验日期，无法执行筛选。' };
  }
  if (!Array.isArray(snapshot.stocks) || snapshot.stocks.length === 0) {
    return { ok: false, code: 'empty-universe', error: '快照没有可筛选的股票。' };
  }

  const symbols = new Set();
  for (const stock of snapshot.stocks) {
    if (!isRecord(stock) || !isText(stock.symbol) || !isText(stock.name)) {
      return { ok: false, code: 'invalid-stock', error: '快照内有股票缺少名称或证券代码。' };
    }
    if (symbols.has(stock.symbol)) {
      return { ok: false, code: 'duplicate-symbol', error: '快照内存在重复证券代码。' };
    }
    symbols.add(stock.symbol);
  }

  const ageDays = (evaluationDate - dataDate) / DAY_MS;
  return {
    ok: true,
    asOf: snapshot.asOf,
    checkedOn: asOf,
    dataDate,
    ageDays,
    historical: ageDays > 0 || ['archive', 'archived', 'historical'].includes(snapshot.mode),
  };
}

function ruleResult(condition, sources, metrics, dataDate) {
  const { metric, operator, threshold } = condition;
  const evidence = isRecord(metrics?.[metric]) ? metrics[metric] : null;
  const source = isText(evidence?.source) && Object.hasOwn(sources, evidence.source)
    ? sources[evidence.source]
    : null;
  const unknown = (reasonCode, reason) => ({
    condition, status: 'unknown', reasonCode, reason, evidence, source,
  });

  if (!evidence) return unknown(...DATA_REASONS.missing);
  if (evidence.status && evidence.status !== 'ok') {
    const [code, reason] = Object.hasOwn(DATA_REASONS, evidence.status)
      ? DATA_REASONS[evidence.status]
      : DATA_REASONS.invalid;
    return unknown(code, isText(evidence.reason) ? evidence.reason : reason);
  }
  if (source?.status && source.status !== 'ok') {
    return unknown('source-error', isText(source.reason) ? source.reason : DATA_REASONS.error[1]);
  }
  if (evidence.value === null || evidence.value === undefined) return unknown(...DATA_REASONS.missing);
  if (!Number.isFinite(evidence.value)) return unknown(...DATA_REASONS.invalid);

  const reportingDate = dateNumber(evidence.asOf);
  if (!Number.isFinite(reportingDate) || !isText(evidence.unit) || !isText(evidence.field)
      || evidence.raw === undefined || evidence.raw === null || !isSourceUrl(source?.url || evidence.url)) {
    return unknown('untraceable', '缺少时点、单位、原始字段或可访问的数据出处。');
  }
  if (evidence.unit !== METRICS[metric].unit) {
    return unknown('untraceable', '数据单位与条件单位不一致，无法直接比较。');
  }
  if (reportingDate > dataDate) {
    return unknown('future', '数据时点晚于快照日期。');
  }

  const isFinancial = FINANCIAL_METRICS.has(metric);
  if (evidence.availableAt !== undefined || isFinancial) {
    const availableDate = dateNumber(evidence.availableAt);
    if (!Number.isFinite(availableDate) || availableDate < reportingDate) {
      return unknown('untraceable', '缺少有效的财务披露日期或数据可用日期。');
    }
    if (availableDate > dataDate) {
      return unknown('future', '该数据在快照日期之后才对外披露。');
    }
  }

  const maxAgeDays = evidence.maxAgeDays ?? (isFinancial ? 183 : 0);
  if (!Number.isInteger(maxAgeDays) || maxAgeDays < 0) {
    return unknown('untraceable', '该字段的时效口径无效。');
  }
  if (dataDate - reportingDate > maxAgeDays * DAY_MS) return unknown(...DATA_REASONS.stale);
  if (metric === 'peTtm' && evidence.value <= 0) {
    return unknown('missing', '市盈率 TTM 非正，无法用于此估值比较。');
  }

  const pass = TESTS[operator](evidence.value, threshold);
  return {
    condition,
    status: pass ? 'pass' : 'fail',
    reasonCode: pass ? 'pass' : 'fail',
    reason: pass ? '达到筛选阈值。' : '未达到筛选阈值。',
    evidence,
    source,
  };
}

export function runScreen(snapshot, conditions, options) {
  const inspect = inspectSnapshot(snapshot, options);
  if (!inspect.ok) return { ...inspect, rows: [], counts: { ...COUNTS } };

  const validation = validateConditions(conditions);
  if (!validation.valid || validation.conditions.length === 0) {
    return {
      ok: false,
      code: 'invalid-conditions',
      error: '请先修正条件冲突或添加至少一项有效条件。',
      validation,
      rows: [],
      counts: { ...COUNTS },
    };
  }

  const { dataDate, ok, ...dates } = inspect;
  const sources = isRecord(snapshot.sources) ? snapshot.sources : {};
  const counts = { ...COUNTS, total: snapshot.stocks.length };
  const rows = snapshot.stocks.map((stock) => {
    const rules = validation.conditions.map((condition) => ruleResult(condition, sources, stock.metrics, dataDate));
    let status = 'matched';
    if (rules.some((rule) => rule.status === 'fail')) status = 'excluded';
    else if (rules.some((rule) => rule.status === 'unknown')) status = 'unknown';
    counts[status] += 1;
    return { ...stock, status, rules };
  });

  return {
    ok,
    ...dates,
    snapshotKey: JSON.stringify(snapshot),
    conditions: validation.conditions,
    sources,
    rows,
    counts,
  };
}

export function diffScreens(previous, next) {
  const empty = { changed: 0, added: [], removed: [], changes: [] };
  if (!previous?.ok || !next?.ok) return { baseline: false, ...empty };
  if (previous.snapshotKey !== next.snapshotKey) {
    return { baseline: false, reason: 'snapshot-changed', ...empty };
  }

  const prior = new Map(previous.rows.map((row) => [row.symbol, row]));
  const changes = next.rows.flatMap((row) => {
    const from = prior.get(row.symbol)?.status;
    return from && from !== row.status
      ? [{ symbol: row.symbol, name: row.name, from, to: row.status }]
      : [];
  });

  return {
    baseline: true,
    changed: changes.length,
    added: changes.filter(({ to }) => to === 'matched'),
    removed: changes.filter(({ from }) => from === 'matched'),
    changes,
  };
}
