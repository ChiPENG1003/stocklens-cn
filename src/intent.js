import { classifyFuzzyIntent } from './intent-model.js';

export const METRICS = Object.freeze({
  revenueGrowth: {
    label: '营业收入同比', unit: '%', description: '披露报告期营业收入对上年同期的变化率。',
    aliases: ['营业总收入同比增长率', '营业收入同比增长率', '营收同比增长率', '营业收入同比增长', '营收同比增长', '营业收入增长率', '营业总收入同比', '营业收入同比', '营收增长率', '营收同比', '营收增速', '收入增速', '营收增长', 'revenueGrowth'],
  },
  profitGrowth: {
    label: '归母净利润同比', unit: '%', description: '披露报告期归属于母公司股东的净利润对上年同期的变化率。',
    aliases: ['归母净利润同比增长率', '净利润同比增长率', '归母净利润同比增长', '净利润同比增长', '净利同比增长', '归母净利润增长率', '净利润增长率', '归母净利润同比', '归母净利同比', '归母利润同比', '净利润同比', '净利同比', '利润同比', '盈利同比', '归母净利润增速', '净利润增速', '净利增速', '净利增长', '利润增长', 'profitGrowth'],
  },
  peTtm: {
    label: '滚动市盈率', unit: '倍', description: '股票市值相对于最近十二个月归母净利润的倍数。',
    aliases: ['市盈率（TTM）', '市盈率(TTM)', '市盈率TTM', '滚动市盈率', '市盈率', 'PE-TTM', 'PE TTM', 'PETTM', 'P/E', 'PE'],
  },
  pb: {
    label: '市净率', unit: '倍', description: '股票市值相对于账面股东权益的倍数。',
    aliases: ['市净率', 'P/B', 'PB'],
  },
  volatility20d: {
    label: '近20日波动率', unit: '%', description: '最近20个交易日日收益率的样本标准差（日频）。', min: 0,
    aliases: ['最近20个交易日日收益率标准差', '近20个交易日波动率', '过去20个交易日波动率', '近20交易日波动率', '20个交易日波动率', '近20日波动率', '过去20日波动率', '20日波动率', '日波动率', '波动率', 'volatility20d'],
  },
  return20d: {
    label: '近20日涨跌幅', unit: '%', description: '从20个交易日前的收盘到快照收盘的累计价格收益率。', min: -100,
    aliases: ['近20个交易日涨跌幅', '过去20个交易日涨跌幅', '近20日累计涨跌幅', '20日累计涨跌幅', '近20日涨跌幅', '过去20日涨跌幅', '20日涨跌幅', '近20日收益率', '20日收益率', '近20日涨幅', '20日涨幅', 'return20d'],
  },
  swing: {
    label: '近20日平均振幅', unit: '%', description: '最近20个交易日内，逐日以昨收为分母计算高低价差，再取算术平均。', min: 0,
    aliases: ['近20个交易日平均振幅', '20个交易日平均振幅', '近20日平均振幅', '20日平均振幅', '近20日振幅', '20日振幅', '平均振幅', '振幅', 'swing'],
  },
  marketCap: {
    label: '总市值', unit: '亿元', description: '股票价格与总股本的乘积，以人民币亿元表示。', min: 0,
    aliases: ['总市值', '市值', 'marketCap'],
  },
  roe: {
    label: '净资产收益率', unit: '%', description: '公司披露的年初至报告期末加权平均净资产收益率。',
    aliases: ['加权平均净资产收益率', '净资产收益率', '净资产回报率', 'ROE'],
  },
});

export const OPERATORS = Object.freeze({ gt: '>', gte: '≥', lt: '<', lte: '≤', eq: '=' });

const phraseFamilies = [
  {
    id: 'operating', tag: 'growth', pattern: /经营(?:状况)?改善|基本面(?:改善|好转)|业绩(?:改善|回暖|好转)|成长性(?:好|较好|较强|不错)/,
    question: '你希望用哪些同比指标定义经营改善？',
    options: [
      { label: '营业收入和归母净利润同比均大于 0%', rules: [['revenueGrowth', 'gt', 0], ['profitGrowth', 'gt', 0]] },
      { label: '营业收入同比大于 5%', rules: [['revenueGrowth', 'gt', 5]] },
      { label: '归母净利润同比大于 5%', rules: [['profitGrowth', 'gt', 5]] },
    ],
  },
  {
    id: 'valuation', tag: 'value', pattern: /估值(?:相对)?(?:合理|偏低|不贵|便宜|较低|有吸引力)|低估值/,
    question: '你希望用哪种估值指标与区间？',
    options: [
      { label: '滚动市盈率大于 0 倍且不超过 30 倍', rules: [['peTtm', 'gt', 0], ['peTtm', 'lte', 30]] },
      { label: '滚动市盈率大于 0 倍且不超过 20 倍', rules: [['peTtm', 'gt', 0], ['peTtm', 'lte', 20]] },
      { label: '市净率大于 0 倍且不超过 3 倍', rules: [['pb', 'gt', 0], ['pb', 'lte', 3]] },
    ],
  },
  {
    id: 'stability', tag: 'stable', pattern: /走势(?:相对|比较|较为)?(?:稳定|稳健|平稳)|低波动|波动(?:较小|不大|较低|小一点)|股价(?:相对|比较)?(?:稳定|平稳)/,
    question: '你希望用哪项波动口径判断走势稳定？',
    options: [
      { label: '近20日波动率不超过 2%', rules: [['volatility20d', 'lte', 2]] },
      { label: '近20日波动率不超过 3%', rules: [['volatility20d', 'lte', 3]] },
    ],
  },
  {
    id: 'size', tag: 'size', pattern: /大盘股|大市值|偏大盘|市值(?:偏大|较大)/,
    question: '你希望设置多大的总市值下限？',
    options: [
      { label: '总市值至少 500 亿元', rules: [['marketCap', 'gte', 500]] },
      { label: '总市值至少 1,000 亿元', rules: [['marketCap', 'gte', 1000]] },
    ],
  },
  {
    id: 'momentum', tag: 'momentum', pattern: /近期(?:涨势|走势)(?:较强|好|强劲)|近期涨幅(?:较大|较高)|短期动量(?:较强|较好)/,
    question: '你希望用什么阈值筛选近期累计涨跌幅？',
    options: [
      { label: '近20日涨跌幅大于 0%', rules: [['return20d', 'gt', 0]] },
      { label: '近20日涨跌幅至少 5%', rules: [['return20d', 'gte', 5]] },
    ],
  },
  {
    id: 'profitability', tag: 'roe', pattern: /ROE(?:较高|高一点)|净资产(?:收益率|回报率)(?:较高|高一点)/i,
    question: '你希望设置多高的净资产收益率下限？',
    options: [
      { label: '净资产收益率至少 5%', rules: [['roe', 'gte', 5]] },
      { label: '净资产收益率至少 10%', rules: [['roe', 'gte', 10]] },
    ],
  },
];

const aliases = Object.entries(METRICS).flatMap(([metric, config]) =>
  config.aliases.map(alias => [alias.normalize('NFKC').toLowerCase(), metric]),
);
const metricByAlias = new Map(aliases);
const metricPattern = new RegExp(
  [...metricByAlias.keys()].sort((a, b) => b.length - a.length).map(alias => {
    const literal = alias.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return /^[a-z]/.test(alias) ? `(?<![a-z])${literal}(?![a-z])` : literal;
  }).join('|'),
  'gi',
);

const operatorByPhrase = new Map([
  ['≥', 'gte'], ['>=', 'gte'], ['=>', 'gte'], ['大于等于', 'gte'], ['大于或等于', 'gte'],
  ['不要低于', 'gte'], ['不能低于', 'gte'], ['不低于', 'gte'], ['不少于', 'gte'], ['不小于', 'gte'], ['至少', 'gte'], ['最低', 'gte'],
  ['≤', 'lte'], ['<=', 'lte'], ['=<', 'lte'], ['小于等于', 'lte'], ['小于或等于', 'lte'],
  ['不要高于', 'lte'], ['不能超过', 'lte'], ['不高于', 'lte'], ['不超过', 'lte'], ['不大于', 'lte'], ['至多', 'lte'], ['最多', 'lte'], ['最高', 'lte'],
  ['>', 'gt'], ['大于', 'gt'], ['高于', 'gt'], ['超过', 'gt'], ['超出', 'gt'],
  ['<', 'lt'], ['小于', 'lt'], ['低于', 'lt'], ['少于', 'lt'], ['不到', 'lt'],
  ['=', 'eq'], ['==', 'eq'], ['为', 'eq'], ['是', 'eq'], ['等于', 'eq'],
]);
const operatorPattern = [...operatorByPhrase.keys()].sort((a, b) => b.length - a.length).join('|');
const numberPattern = '[+−-]?(?:\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?|\\d+(?:\\.\\d+)?|\\.\\d+|零)';
const unitPattern = '个百分点|%|倍|万亿元?|亿元?|万元?|元';
const valuePattern = `(${numberPattern})\\s*(${unitPattern})?`;
const metricSuffix = /^\s*(?:的?(?:指标|数值|比例))?\s*(?:要求|需要|应该|必须|应当|须|要(?!低于|高于)|得)?\s*/;
const afterMetric = new RegExp(`^(${operatorPattern})\\s*${valuePattern}`);
const beforeMetric = new RegExp(`(${operatorPattern})\\s*${valuePattern}\\s*(?:的\\s*)?$`);
const trailingOperator = new RegExp(`^${valuePattern}\\s*(以上|以下|或更高|或更低|以内|及以上|及以下)`);
const interval = new RegExp(`^(?:介于|介乎|在|从)?\\s*${valuePattern}\\s*(?:至|到|和|~|～|—|–|-)\\s*${valuePattern}\\s*(?:之间|以内)?`);
const signAfterMetric = /^(?:为|是)?\s*(正数?|负数?)(?=$|[\s,，。；;、且并)])/;
const clauseSeparator = /[;；。!！?？、\n]|(?<!\d),|,(?!\d)/;
const conjunction = /^\s*(?:而且|并且|以及|同时|且|并|还要|和|与|\band\b)\s*/i;
const continuation = /^\s*(?:$|[;；。!！?？、）)\]，\n]|,(?!\s*\d)|而且|以及|同时|且|并|还要|和|与|的|\band\b)/i;

const unsupportedMetrics = [
  /扣非(?:归母)?净利润(?:同比|增速)?/, /动态市盈率|静态市盈率|预测市盈率|预测PE/i,
  /流通市值/, /市销率/, /股价(?=\s*(?:[<>≤≥=]|低于|高于|小于|大于|超过|至少|不超过|不高于|不低于|在\d))|收盘价|开盘价/,
  /滚动股息率|股息率|分红收益率|高股息|高分红|dividendYield/i,
  /(?:营业收入|营收|归母净利润|净利润)(?=\s*(?:环比|[<>≤≥=]|低于|高于|小于|大于|超过|至少|不超过|不高于|不低于))/,
  /成交量/, /成交额/, /换手率/, /资金净流入|主力资金|北向资金/,
  /负债率|杠杆率/, /毛利率|净利率/, /经营现金流|自由现金流/, /最大回撤|抗跌/, /(?:上证|沪深|中证)\d+/,
  /\bST\b|退市股|港股|美股|北交所|科创板|创业板/i,
  /总资产(?:收益率|回报率)|\bROA\b|\bESG\b|护城河|年化波动率|估值波动|股东权益很低/i,
  /(?:中长期|长周期|长期|中期)\s*(?:股价|涨幅|收益率|波动率|走势)/,
  /(?:去年|前年|20\d{2}年|过去[一二三四五六七八九十两\d]+年)(?:全年|年初至今|[一二三四1234]季(?:度)?|年报|中报|上半年|下半年|\s){0,3}(?:归母净利润|净利润|营业收入|营收|ROE)(?:同比|增速|增长率)?/i,
  /内幕消息|不等于|≠|!=/,
  /(?:近|过去|最近|前)?\s*(?:(?<!\d)(?!20\s*(?:个)?(?:交易)?日)\d+|[一二三四五六七八九十两]+)\s*(?:个)?(?:交易)?(?:日|天|周|月|年)\s*(?:累计|平均)?(?:波动率|涨跌幅|涨幅|收益率|振幅)/,
  /(?:日内|当日|今日)振幅/,
];

const complianceRules = [
  {
    code: 'investmentAdvice',
    pattern: /(?:推荐|建议)(?:我)?(?:立即|现在)?(?:买入|卖出|建仓|清仓|加仓|减仓)|买哪(?:个|只)|(?:该|应该|能不能|要不要|值不值得)(?:现在)?(?:买入?|卖出?|建仓|清仓|加仓|减仓)|值?不?值得买|买不买|卖不卖|买卖(?:建议|指令)|代我(?:买|卖|下单)|(?:直接|马上|自动|替我|帮我)(?:买入|卖出|下单|清仓|加仓|减仓)|buy or sell/i,
    message: '这个产品提供数据筛选与证据解释。请把买卖请求改写为可核对的筛选条件。',
  },
  {
    code: 'guarantee',
    pattern: /稳赚|包赚|保本(?:保收益)?|(?:保证|确保|承诺)(?:能|会|获得)?(?:盈利|赚钱|收益|上涨|翻倍)|年化收益保证|无风险收益|guaranteed returns?/i,
    message: '筛选结果无法保证未来表现。请改用已披露数据或历史价格指标进行比较。',
  },
  {
    code: 'prediction',
    pattern: /必(?:定)?(?:涨停|上涨|下跌|翻倍)|一定(?:会)?(?:涨停|上涨|下跌|翻倍)|(?:明天|下周|下月|下个月|未来)(?:一定|会|能)?(?:涨停|上涨|下跌|暴涨|暴跌|翻倍|赚钱)|(?:预测|算出|告诉我)(?:.{0,10})(?:明天|下周|下月|未来)(?:.{0,10})(?:涨|跌|目标价)|(?:明天|下周|下月)(?:会)?(?:涨还是跌|是涨是跌|涨不涨|跌不跌)/,
    message: '产品只处理当前可追溯的数据条件。请将确定性预测改写为历史价格条件。',
  },
  {
    code: 'privacy',
    pattern: /\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|(?<!\d)1[3-9]\d{9}(?!\d)|身份证(?:号码)?\s*[为是:=]?\s*\d{15,17}[\dX]|\bsk-[A-Z0-9_-]{16,}\b/i,
    message: '输入可能包含个人资料或密钥。请删除敏感信息，使用匿名条件。',
  },
];

export function checkCompliance(input) {
  const text = String(input ?? '').normalize('NFKC');
  const request = text.replace(/(?:不用|不要|无需|无须|不想要|不需要|禁止)(?:给我|提供|给出)?\s*(?:任何|具体|直接)?\s*(?:买卖建议|买卖指令|收益承诺|涨跌预测)/g, '');
  const flags = complianceRules.filter(rule => rule.pattern.test(request)).map(({ code, message }) => ({ code, message }));
  return { blocked: flags.length > 0, flags };
}

function thresholdFor(metric, raw, unit) {
  const value = raw === '零' ? 0 : Number(raw.replaceAll(',', '').replace('−', '-'));
  const expectedUnit = METRICS[metric].unit;
  if (expectedUnit === '亿元') {
    const conversions = { 万亿元: 1e4, 万亿: 1e4, 亿元: 1, 亿: 1, 万元: 1e-4, 万: 1e-4, 元: 1e-8 };
    return unit && !Object.hasOwn(conversions, unit) ? null : value * (conversions[unit] ?? 1);
  }
  if (unit && unit !== expectedUnit && !(expectedUnit === '%' && unit === '个百分点')) return null;
  return value;
}

function readBounds(metric, suffix, prefix) {
  const expression = suffix.replace(metricSuffix, '');
  const range = expression.match(interval);
  if (range && continuation.test(expression.slice(range[0].length))) {
    const [, from, fromUnit, to, toUnit] = range;
    return [
      ['gte', thresholdFor(metric, from, fromUnit ?? toUnit)],
      ['lte', thresholdFor(metric, to, toUnit ?? fromUnit)],
    ];
  }
  const comparison = expression.match(afterMetric);
  if (comparison) {
    const result = [];
    let remaining = expression;
    let bound = comparison;
    do {
      const [, operator, raw, unit] = bound;
      result.push([operatorByPhrase.get(operator), thresholdFor(metric, raw, unit)]);
      remaining = remaining.slice(bound[0].length);
      if (!continuation.test(remaining)) return [];
      const join = remaining.match(conjunction);
      if (!join) break;
      remaining = remaining.slice(join[0].length);
      bound = remaining.match(afterMetric);
    } while (bound);
    return result;
  }
  const postposition = expression.match(trailingOperator);
  if (postposition && continuation.test(expression.slice(postposition[0].length))) {
    const [, raw, unit, operator] = postposition;
    const direction = ['以上', '或更高', '及以上'].includes(operator) ? 'gte' : 'lte';
    return [[direction, thresholdFor(metric, raw, unit)]];
  }
  const sign = expression.match(signAfterMetric);
  if (sign) return [[sign[1].startsWith('正') ? 'gt' : 'lt', 0]];
  const prefixBound = prefix.match(beforeMetric);
  if (prefixBound) return [[operatorByPhrase.get(prefixBound[1]), thresholdFor(metric, prefixBound[2], prefixBound[3])]];
  return [];
}

function clausesOf(text) {
  const clauses = [];
  let start = 0;
  for (const separator of text.matchAll(new RegExp(clauseSeparator.source, 'g'))) {
    clauses.push({ start, end: separator.index, phrase: text.slice(start, separator.index).trim() });
    start = separator.index + separator[0].length;
  }
  clauses.push({ start, end: text.length, phrase: text.slice(start).trim() });
  return clauses;
}

const negationPattern = '排除|剔除|去掉|避免|拒绝|不要|不考虑|不包含|不希望|不太想要|不想要|不接受|不是想要';
const boundNegation = new RegExp(`(?:${negationPattern})\\s*(?:所有|那些|任何)?\\s*$`);
const phraseNegation = new RegExp(`^(?:${negationPattern})`);

function isNegated(prefix) {
  return boundNegation.test(prefix);
}

const reversedOperator = { gt: 'lte', gte: 'lt', lt: 'gte', lte: 'gt' };

function clarificationOptions(family, phrase) {
  return family.options.map(({ label, rules }, optionIndex) => ({
    label,
    conditions: rules.map(([metric, operator, threshold], index) => ({
      id: `suggestion-${family.id}-${optionIndex + 1}-${index + 1}`, metric, operator, threshold, origin: 'suggested', phrase,
    })),
  }));
}

function clarifyFamily(family, phrase, negated = false, assessment = classifyFuzzyIntent(phrase)) {
  const agreesWithFamily = assessment.tag === family.tag;
  return {
    id: family.id,
    phrase,
    question: negated ? `请用数值条件说明希望保留的范围，原文使用了「${phrase}」的排除表达。` : family.question,
    options: negated ? [] : clarificationOptions(family, phrase),
    ...(agreesWithFamily && !negated ? { model: {
      name: assessment.model, score: assessment.score, margin: assessment.margin, example: assessment.example, tag: assessment.tag,
    } } : {}),
  };
}

export function parseIntent(input) {
  const text = String(input ?? '').normalize('NFKC').trim();
  const compliance = checkCompliance(text);
  const conditions = [];
  const clarifications = [];
  const unsupported = [];
  const result = { conditions, clarifications, unsupported, compliance };
  if (compliance.blocked) return result;
  if (!text || text.length > 500) {
    unsupported.push(text ? '请将选股意图精简到 500 字以内。' : '请输入需要筛选的股票特征。');
    return result;
  }

  const clauses = clausesOf(text);
  const coveredClauses = new Set();
  const unsupportedMentions = unsupportedMetrics.flatMap(pattern =>
    [...text.matchAll(new RegExp(pattern.source, `${pattern.flags}g`))].map(match =>
      ({ start: match.index, end: match.index + match[0].length, phrase: match[0] }),
    ),
  );
  for (const { phrase } of unsupportedMentions) unsupported.push(`当前数据集未提供「${phrase}」条件。`);
  for (const clause of clauses) {
    if (unsupportedMentions.some(({ start }) => start >= clause.start && start < clause.end)) coveredClauses.add(clause);
  }

  const matches = [...text.matchAll(metricPattern)];
  const explicitMetrics = new Set();
  if (/或者|抑或|或(?!等于|更高|更低)|\bOR\b/i.test(text)) {
    clarifications.push({
      id: 'disjunction', phrase: '或', question: '当前条件组合使用「同时满足」。请选定一组条件，或分别运行两次筛选。', options: [],
    });
    return result;
  }

  for (const [index, match] of matches.entries()) {
    const metric = metricByAlias.get(match[0].toLowerCase());
    if (unsupportedMentions.some(({ start, end }) => start <= match.index && end > match.index)) continue;
    const clause = clauses.find(entry => entry.start <= match.index && match.index < entry.end);
    coveredClauses.add(clause);
    const end = match.index + match[0].length;
    const precedingEnd = index === 0 ? clause.start : Math.max(clause.start, matches[index - 1].index + matches[index - 1][0].length);
    const suffix = text.slice(end, Math.min(clause.end, matches[index + 1]?.index ?? text.length));
    const prefix = text.slice(precedingEnd, match.index);
    const bounds = readBounds(metric, suffix, prefix);
    const negated = isNegated(prefix);
    const { phrase } = clause;
    const isAmbiguousNegation = negated && (bounds.length !== 1 || !reversedOperator[bounds[0][0]]);
    if (bounds.length && !isAmbiguousNegation && bounds.every(([, threshold]) => Number.isFinite(threshold))) {
      explicitMetrics.add(metric);
      for (const [operator, raw] of bounds) {
        const threshold = Object.is(raw, -0) ? 0 : raw;
        conditions.push({
          id: `explicit-${conditions.length + 1}`, metric, operator: negated ? reversedOperator[operator] : operator,
          threshold, origin: 'explicit', phrase,
        });
      }
    } else if (bounds.length || !phraseFamilies.some(family => family.pattern.test(phrase))) {
      clarifications.push({
        id: `metric-${metric}-${index + 1}`, phrase,
        question: isAmbiguousNegation
          ? `请直接写出要保留的${METRICS[metric].label}范围。`
          : `请为${METRICS[metric].label}指定比较符与阈值，单位为${METRICS[metric].unit}。`,
        options: [],
      });
    }
  }

  for (const family of phraseFamilies) {
    const match = text.match(family.pattern);
    if (!match) continue;
    if (unsupportedMentions.some(({ start, end }) => start < match.index + match[0].length && end > match.index)) continue;
    coveredClauses.add(clauses.find(clause => clause.start <= match.index && match.index < clause.end));
    const matchedClauses = conditions.filter(condition => condition.phrase.includes(match[0]));
    const resolvedByExplicit = family.options.some(option => option.rules.every(([metric]) =>
      explicitMetrics.has(metric) && matchedClauses.some(condition => condition.metric === metric),
    ));
    if (resolvedByExplicit) continue;
    const negated = isNegated(text.slice(0, match.index));
    clarifications.push(clarifyFamily(family, match[0], negated));
  }

  for (const clause of clauses) {
    if (coveredClauses.has(clause) || !clause.phrase) continue;
    const cleaned = clause.phrase.replace(/^(?:请|帮我|我想要?|我希望|给我|还要|并且|同时|另外|筛选|选出|找出|查看|股票|一组|一些|A股|的|\s)+/i, '');
    if (!cleaned || /^(?:无需|不用|不要|不需要)(?:给我|提供)?(?:任何)?(?:买卖建议|买卖指令|收益承诺|涨跌预测)$/.test(cleaned)) continue;
    const assessment = classifyFuzzyIntent(cleaned);
    const family = phraseFamilies.find(candidate => candidate.tag === assessment.tag);
    if (family && !clarifications.some(clarification => clarification.id === family.id)) {
      clarifications.push(clarifyFamily(family, cleaned, phraseNegation.test(cleaned), assessment));
    } else {
      unsupported.push(`无法将「${clause.phrase}」可靠转换为受支持的数据条件，请补充指标和阈值。`);
    }
  }

  if (!conditions.length && !clarifications.length && !unsupported.length) {
    unsupported.push('没有识别到可执行的指标。请使用如「营收同比大于 5%，滚动市盈率不超过 30 倍」的写法。');
  }
  return result;
}

export function validateConditions(input) {
  const errors = [];
  const conflicts = [];
  const conditions = [];
  const result = { valid: false, errors, conflicts, conditions };
  if (!Array.isArray(input) || !input.length || input.length > 30) {
    errors.push({ code: 'conditionCount', message: '请设置 1 至 30 条筛选条件。' });
    return result;
  }

  const ids = new Set();
  for (const [index, entry] of input.entries()) {
    const condition = entry ?? {};
    const { id = `manual-${index + 1}`, metric, operator, threshold, origin, phrase } = condition;
    const config = typeof metric === 'string' && Object.hasOwn(METRICS, metric) ? METRICS[metric] : undefined;
    const normalizedId = typeof id === 'string' && id.length <= 100 ? id : '';
    if (!normalizedId || ids.has(normalizedId)) {
      errors.push({ code: 'conditionId', conditionId: normalizedId, message: `第 ${index + 1} 条条件的标识无效或重复。` });
      continue;
    }
    ids.add(normalizedId);
    if (!config || typeof operator !== 'string' || !Object.hasOwn(OPERATORS, operator)) {
      errors.push({ code: 'conditionSchema', conditionId: id, message: `第 ${index + 1} 条条件的指标或比较符无效。` });
      continue;
    }
    if (!Number.isFinite(threshold) || (config.min !== undefined && threshold < config.min)) {
      errors.push({ code: 'conditionThreshold', conditionId: id, message: `请为${config.label}输入可用的${config.unit}数值${config.min === undefined ? '' : `，最小值为 ${config.min}`}。` });
      continue;
    }
    conditions.push({
      id, metric, operator, threshold,
      origin: ['explicit', 'suggested', 'manual', 'ai'].includes(origin) ? origin : 'manual',
      ...(typeof phrase === 'string' ? { phrase: phrase.slice(0, 500) } : {}),
    });
  }

  for (const metric of new Set(conditions.map(condition => condition.metric))) {
    let lower;
    let upper;
    for (const condition of conditions.filter(entry => entry.metric === metric)) {
      const { operator, threshold } = condition;
      if (['eq', 'gt', 'gte'].includes(operator) && (!lower || threshold > lower.threshold || (threshold === lower.threshold && operator === 'gt'))) {
        lower = condition;
      }
      if (['eq', 'lt', 'lte'].includes(operator) && (!upper || threshold < upper.threshold || (threshold === upper.threshold && operator === 'lt'))) {
        upper = condition;
      }
    }
    if (lower && upper && (lower.threshold > upper.threshold || (lower.threshold === upper.threshold && (lower.operator === 'gt' || upper.operator === 'lt')))) {
      const label = METRICS[metric].label;
      conflicts.push({
        metric, conditionIds: [lower.id, upper.id],
        message: `${label} ${OPERATORS[lower.operator]} ${lower.threshold} 与 ${OPERATORS[upper.operator]} ${upper.threshold} 无法同时满足。`,
      });
    }
  }
  result.valid = !errors.length && !conflicts.length;
  return result;
}
