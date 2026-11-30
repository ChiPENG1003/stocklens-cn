"""Deterministic Chinese stock-screening intent parser and rule validation."""

import re
import unicodedata
from itertools import accumulate, groupby
from math import isfinite

from .intent_model import classify_fuzzy_intent


INDUSTRIES = ("银行", "保险", "白酒", "家电", "汽车", "电池", "通信运营", "公用事业", "光伏", "医药")


METRICS = {
    "revenueGrowth": {
        "label": "营业收入同比",
        "unit": "%",
        "description": "披露报告期营业收入对上年同期的变化率。",
        "aliases": [
            "营业总收入同比增长率",
            "营业收入同比增长率",
            "营收同比增长率",
            "营业收入同比增长",
            "营收同比增长",
            "营业收入增长率",
            "营业总收入同比",
            "营业收入同比",
            "营收增长率",
            "营收同比",
            "营收增速",
            "收入增速",
            "营收增长",
            "revenueGrowth"
        ]
    },
    "profitGrowth": {
        "label": "归母净利润同比",
        "unit": "%",
        "description": "披露报告期归属于母公司股东的净利润对上年同期的变化率。",
        "aliases": [
            "归母净利润同比增长率",
            "净利润同比增长率",
            "归母净利润同比增长",
            "净利润同比增长",
            "净利同比增长",
            "归母净利润增长率",
            "净利润增长率",
            "归母净利润同比",
            "归母净利同比",
            "归母利润同比",
            "净利润同比",
            "净利同比",
            "利润同比",
            "盈利同比",
            "归母净利润增速",
            "净利润增速",
            "净利增速",
            "净利增长",
            "利润增长",
            "profitGrowth"
        ]
    },
    "peTtm": {
        "label": "滚动市盈率",
        "unit": "倍",
        "description": "股票市值相对于最近十二个月归母净利润的倍数。",
        "aliases": [
            "市盈率（TTM）",
            "市盈率(TTM)",
            "市盈率TTM",
            "滚动市盈率",
            "市盈率",
            "PE-TTM",
            "PE TTM",
            "PETTM",
            "P/E",
            "PE"
        ]
    },
    "pb": {
        "label": "市净率",
        "unit": "倍",
        "description": "股票市值相对于账面股东权益的倍数。",
        "aliases": [
            "市净率",
            "P/B",
            "PB"
        ]
    },
    "volatility20d": {
        "label": "近20日波动率",
        "unit": "%",
        "description": "最近20个交易日日收益率的样本标准差（日频）。",
        "min": 0,
        "aliases": [
            "最近20个交易日日收益率标准差",
            "近20个交易日波动率",
            "过去20个交易日波动率",
            "近20交易日波动率",
            "20个交易日波动率",
            "近20日波动率",
            "过去20日波动率",
            "20日波动率",
            "日波动率",
            "波动率",
            "volatility20d"
        ]
    },
    "return20d": {
        "label": "近20日涨跌幅",
        "unit": "%",
        "description": "从20个交易日前的收盘到快照收盘的累计价格收益率。",
        "min": -100,
        "aliases": [
            "近20个交易日涨跌幅",
            "过去20个交易日涨跌幅",
            "近20日累计涨跌幅",
            "20日累计涨跌幅",
            "近20日涨跌幅",
            "过去20日涨跌幅",
            "20日涨跌幅",
            "近20日收益率",
            "20日收益率",
            "近20日涨幅",
            "20日涨幅",
            "return20d"
        ]
    },
    "swing": {
        "label": "近20日平均振幅",
        "unit": "%",
        "description": "最近20个交易日内，逐日以昨收为分母计算高低价差，再取算术平均。",
        "min": 0,
        "aliases": [
            "近20个交易日平均振幅",
            "20个交易日平均振幅",
            "近20日平均振幅",
            "20日平均振幅",
            "近20日振幅",
            "20日振幅",
            "平均振幅",
            "振幅",
            "swing"
        ]
    },
    "marketCap": {
        "label": "总市值",
        "unit": "亿元",
        "description": "股票价格与总股本的乘积，以人民币亿元表示。",
        "min": 0,
        "aliases": [
            "总市值",
            "市值",
            "marketCap"
        ]
    },
    "roe": {
        "label": "净资产收益率",
        "unit": "%",
        "description": "公司披露的年初至报告期末加权平均净资产收益率。",
        "aliases": [
            "加权平均净资产收益率",
            "净资产收益率",
            "净资产回报率",
            "ROE"
        ]
    },
    "industry": {
        "label": "行业",
        "unit": "类别",
        "type": "category",
        "description": "匹配当前演示样本中的项目行业标签。",
        "operators": ["eq"],
        "options": list(INDUSTRIES),
    },
}

OPERATORS = {"gt":">","gte":"≥","lt":"<","lte":"≤","eq":"="}


_OPERATOR_BY_PHRASE = {'≥': 'gte',
 '>=': 'gte',
 '=>': 'gte',
 '大于等于': 'gte',
 '大于或等于': 'gte',
 '不要低于': 'gte',
 '不能低于': 'gte',
 '不低于': 'gte',
 '不少于': 'gte',
 '不小于': 'gte',
 '至少': 'gte',
 '最低': 'gte',
 '≤': 'lte',
 '<=': 'lte',
 '=<': 'lte',
 '小于等于': 'lte',
 '小于或等于': 'lte',
 '不要高于': 'lte',
 '不能超过': 'lte',
 '不高于': 'lte',
 '不超过': 'lte',
 '不大于': 'lte',
 '至多': 'lte',
 '最多': 'lte',
 '最高': 'lte',
 '>': 'gt',
 '大于': 'gt',
 '高于': 'gt',
 '超过': 'gt',
 '超出': 'gt',
 '<': 'lt',
 '小于': 'lt',
 '低于': 'lt',
 '少于': 'lt',
 '不到': 'lt',
 '=': 'eq',
 '==': 'eq',
 '为': 'eq',
 '是': 'eq',
 '等于': 'eq'}

_FAMILIES = (
    ('operating', 'growth', '你希望用哪些同比指标定义经营改善？',
     re.compile('经营(?:状况)?改善|基本面(?:改善|好转)|业绩(?:改善|回暖|好转)|成长性(?:好|较好|较强|不错)'),
     [('营业收入和归母净利润同比均大于 0%', [['revenueGrowth', 'gt', 0], ['profitGrowth', 'gt', 0]]), ('营业收入同比大于 5%', [['revenueGrowth', 'gt', 5]]), ('归母净利润同比大于 5%', [['profitGrowth', 'gt', 5]])]),
    ('valuation', 'value', '你希望用哪种估值指标与区间？',
     re.compile('估值(?:相对)?(?:合理|偏低|不贵|便宜|较低|有吸引力)|低估值'),
     [('滚动市盈率大于 0 倍且不超过 30 倍', [['peTtm', 'gt', 0], ['peTtm', 'lte', 30]]), ('滚动市盈率大于 0 倍且不超过 20 倍', [['peTtm', 'gt', 0], ['peTtm', 'lte', 20]]), ('市净率大于 0 倍且不超过 3 倍', [['pb', 'gt', 0], ['pb', 'lte', 3]])]),
    ('stability', 'stable', '你希望用哪项波动口径判断走势稳定？',
     re.compile('走势(?:相对|比较|较为)?(?:稳定|稳健|平稳)|低波动|波动(?:较小|不大|较低|小一点)|股价(?:相对|比较)?(?:稳定|平稳)'),
     [('近20日波动率不超过 2%', [['volatility20d', 'lte', 2]]), ('近20日波动率不超过 3%', [['volatility20d', 'lte', 3]])]),
    ('size', 'size', '你希望设置多大的总市值下限？',
     re.compile('大盘股|大市值|偏大盘|市值(?:偏大|较大)'),
     [('总市值至少 500 亿元', [['marketCap', 'gte', 500]]), ('总市值至少 1,000 亿元', [['marketCap', 'gte', 1000]])]),
    ('momentum', 'momentum', '你希望用什么阈值筛选近期累计涨跌幅？',
     re.compile('近期(?:涨势|走势)(?:较强|好|强劲)|近期涨幅(?:较大|较高)|短期动量(?:较强|较好)'),
     [('近20日涨跌幅大于 0%', [['return20d', 'gt', 0]]), ('近20日涨跌幅至少 5%', [['return20d', 'gte', 5]])]),
    ('profitability', 'roe', '你希望设置多高的净资产收益率下限？',
     re.compile('ROE(?:较高|高一点)|净资产(?:收益率|回报率)(?:较高|高一点)', re.IGNORECASE),
     [('净资产收益率至少 5%', [['roe', 'gte', 5]]), ('净资产收益率至少 10%', [['roe', 'gte', 10]])]),
)

_UNSUPPORTED_METRICS = (
    re.compile('扣非(?:归母)?净利润(?:同比|增速)?'),
    re.compile('动态市盈率|静态市盈率|预测市盈率|预测PE', re.IGNORECASE | re.ASCII),
    re.compile('流通市值'),
    re.compile('市销率'),
    re.compile('股价(?=\\s*(?:[<>≤≥=]|低于|高于|小于|大于|超过|至少|不超过|不高于|不低于|在\\d))|收盘价|开盘价'),
    re.compile('滚动股息率|股息率|分红收益率|高股息|高分红|dividendYield', re.IGNORECASE | re.ASCII),
    re.compile('(?:营业收入|营收|归母净利润|净利润)(?=\\s*(?:环比|[<>≤≥=]|低于|高于|小于|大于|超过|至少|不超过|不高于|不低于))'),
    re.compile('成交量'),
    re.compile('成交额'),
    re.compile('换手率'),
    re.compile('资金净流入|主力资金|北向资金'),
    re.compile('负债率|杠杆率'),
    re.compile('毛利率|净利率'),
    re.compile('经营现金流|自由现金流'),
    re.compile('最大回撤|抗跌'),
    re.compile('(?:上证|沪深|中证)\\d+'),
    re.compile('\\bST\\b|退市股|港股|美股|北交所|科创板|创业板', re.IGNORECASE | re.ASCII),
    re.compile('总资产(?:收益率|回报率)|\\bROA\\b|\\bESG\\b|护城河|年化波动率|估值波动|股东权益很低', re.IGNORECASE | re.ASCII),
    re.compile('(?:中长期|长周期|长期|中期)\\s*(?:股价|涨幅|收益率|波动率|走势)'),
    re.compile('(?:去年|前年|20\\d{2}年|过去[一二三四五六七八九十两\\d]+年)(?:全年|年初至今|[一二三四1234]季(?:度)?|年报|中报|上半年|下半年|\\s){0,3}(?:归母净利润|净利润|营业收入|营收|ROE)(?:同比|增速|增长率)?', re.IGNORECASE | re.ASCII),
    re.compile('内幕消息|不等于|≠|!='),
    re.compile('(?:近|过去|最近|前)?\\s*(?:(?<!\\d)(?!20\\s*(?:个)?(?:交易)?日)\\d+|[一二三四五六七八九十两]+)\\s*(?:个)?(?:交易)?(?:日|天|周|月|年)\\s*(?:累计|平均)?(?:波动率|涨跌幅|涨幅|收益率|振幅)'),
    re.compile('(?:日内|当日|今日)振幅'),
)

_COMPLIANCE_RULES = (
    ('investmentAdvice',
     re.compile('(?:推荐|建议)(?:我)?(?:立即|现在)?(?:买入|卖出|建仓|清仓|加仓|减仓)|买哪(?:个|只)|(?:该|应该|能不能|要不要|值不值得)(?:现在)?(?:买入?|卖出?|建仓|清仓|加仓|减仓)|值?不?值得买|买不买|卖不卖|买卖(?:建议|指令)|代我(?:买|卖|下单)|(?:直接|马上|自动|替我|帮我)(?:买入|卖出|下单|清仓|加仓|减仓)|buy or sell', re.IGNORECASE | re.ASCII),
     '这个产品提供数据筛选与证据解释。请把买卖请求改写为可核对的筛选条件。'),
    ('guarantee',
     re.compile('稳赚|包赚|保本(?:保收益)?|(?:保证|确保|承诺)(?:能|会|获得)?(?:盈利|赚钱|收益|上涨|翻倍)|年化收益保证|无风险收益|guaranteed returns?', re.IGNORECASE | re.ASCII),
     '筛选结果无法保证未来表现。请改用已披露数据或历史价格指标进行比较。'),
    ('prediction',
     re.compile('必(?:定)?(?:涨停|上涨|下跌|翻倍)|一定(?:会)?(?:涨停|上涨|下跌|翻倍)|(?:明天|下周|下月|下个月|未来)(?:一定|会|能)?(?:涨停|上涨|下跌|暴涨|暴跌|翻倍|赚钱)|(?:预测|算出|告诉我)(?:.{0,10})(?:明天|下周|下月|未来)(?:.{0,10})(?:涨|跌|目标价)|(?:明天|下周|下月)(?:会)?(?:涨还是跌|是涨是跌|涨不涨|跌不跌)'),
     '产品只处理当前可追溯的数据条件。请将确定性预测改写为历史价格条件。'),
    ('privacy',
     re.compile('\\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\\.[A-Z]{2,}\\b|(?<!\\d)1[3-9]\\d{9}(?!\\d)|身份证(?:号码)?\\s*[为是:=]?\\s*\\d{15,17}[\\dX]|\\bsk-[A-Z0-9_-]{16,}\\b', re.IGNORECASE | re.ASCII),
     '输入可能包含个人资料或密钥。请删除敏感信息，使用匿名条件。'),
)

_ALIAS_TO_METRIC = {
    unicodedata.normalize("NFKC", alias).lower(): metric
    for metric, config in METRICS.items()
    for alias in config.get("aliases", ())
}


def _alias_expression(alias):
    escaped = re.escape(alias)
    return rf"(?<![a-z]){escaped}(?![a-z])" if re.match("[a-z]", alias) else escaped


_METRIC_PATTERN = re.compile(
    "|".join(map(_alias_expression, sorted(_ALIAS_TO_METRIC, key=len, reverse=True))), re.IGNORECASE | re.ASCII,
)
_OPERATOR_PATTERN = "|".join(map(re.escape, sorted(_OPERATOR_BY_PHRASE, key=len, reverse=True)))
_NUMBER = r"[+−-]?(?:[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?|\.[0-9]+|零)"
_VALUE = rf"({_NUMBER})\s*(个百分点|%|倍|万亿元?|亿元?|万元?|元)?"
_DISJUNCTION = re.compile(r"或者|抑或|或(?!等于|更高|更低)|\bOR\b", re.IGNORECASE | re.ASCII)
_CLAUSE_SEPARATOR = re.compile(r"[;；。!！?？、\n]|(?<![0-9]),|,(?![0-9])")
_CONJUNCTION = re.compile(r"而且|并且|以及|同时|且|并(?!购|表)|还要|和|与|\band\b", re.IGNORECASE | re.ASCII)
_METRIC_SUFFIX = re.compile(r"^\s*(?:的?(?:指标|数值|比例))?\s*(?:要求|需要|应该|必须|应当|须|要(?!低于|高于)|得)?\s*")
_AFTER = re.compile(rf"^({_OPERATOR_PATTERN})\s*{_VALUE}")
_BEFORE = re.compile(rf"({_OPERATOR_PATTERN})\s*{_VALUE}\s*(?:的\s*)?$")
_TRAILING = re.compile(rf"^{_VALUE}\s*(以上|以下|或更高|或更低|以内|及以上|及以下)")
_INTERVAL = re.compile(rf"^(?:介于|介乎|在|从)?\s*{_VALUE}\s*(?:至|到|和|~|～|—|–|-)\s*{_VALUE}\s*(?:之间|以内)?")
_SIGN = re.compile(r"^(?:为|是)?\s*(正数?|负数?)")
_BOUNDARY = re.compile(r"^\s*(?:$|[;；。!！?？、）)\]，\n]|,(?!\s*[0-9])|而且|以及|同时|且|并|还要|和|与|的|\band\b)", re.IGNORECASE)
_NEGATION = "排除|剔除|去掉|避免|拒绝|不要|不考虑|不包含|不希望|不太想要|不想要|不接受|不是想要"
_BEFORE_NEGATION = re.compile(rf"(?:{_NEGATION})\s*(?:所有|那些|任何)?\s*$")
_PHRASE_NEGATION = re.compile(rf"^(?:{_NEGATION})")
_REVERSE = {"gt": "lte", "gte": "lt", "lt": "gte", "lte": "gt"}
_CAP_UNITS = {"万亿元": 1e4, "万亿": 1e4, "亿元": 1, "亿": 1, "万元": 1e-4, "万": 1e-4, "元": 1e-8}
_FINANCIAL_METRICS = {"revenueGrowth", "profitGrowth", "roe"}
_FINANCIAL_PERIOD = re.compile(
    r"(?:连续|连着|每个?|最近|近|过去|截至|第)\s*[一二三四五六七八九十两0-9]+\s*(?:个)?(?:季度|季|期)"
    r"|(?:单季|逐季|每(?:个|一)?季(?:度)?|任一季度|去年|前年|上季度|上季|上半年|下半年|本季|一季报|二季报|三季报|四季报|中报|年报)"
)
_INDUSTRY_LABELS = "|".join(INDUSTRIES)
_INDUSTRY_NOUN = r"(?:行业|板块|股票|股(?!价|息|权|东|份|利|市))"
_INDUSTRY_SELECTION = r"只看|只考虑|只选|只限|仅看|仅选|仅考虑|仅限|限定(?:为)?|限于|锁定"
_INDUSTRY_PATTERN = re.compile(
    rf"(?:行业|板块)\s*(?:等于|属于|为|是|=|:|限定为|只选)\s*"
    rf"(?P<field>{_INDUSTRY_LABELS})(?:{_INDUSTRY_NOUN}|(?=\s*$))"
    rf"|(?:{_INDUSTRY_SELECTION})\s*(?P<selection>{_INDUSTRY_LABELS})(?:{_INDUSTRY_NOUN}|(?=\s*$))"
    rf"|(?P<noun>{_INDUSTRY_LABELS})\s*{_INDUSTRY_NOUN}"
    rf"|^\s*(?P<plain>{_INDUSTRY_LABELS})\s*$"
)
_INDUSTRY_QUALIFIER = re.compile(
    r"(?:排除|剔除|去掉|避开|避免|不看|不选|不考虑|不包含|不包括|不含|不限于|"
    r"不想要|不太想要|不需要|不希望|不接受|不要(?:看|选|考虑)?|非|不|"
    r"中小|股份制|国有|民营|地方|大型|中资|外资|城商|农商|区域性|全国性)"
    r"\s*(?:(?:所有|任何|这些|那些)\s*)?$"
)
_INDUSTRY_REJECTION = re.compile(
    r"^\s*(?:不是(?:我)?(?:想要|要|考虑|需要)的?|(?:我)?不(?:考虑|选|看|想要)(?:的)?)\s*(?:吧)?$"
)
_UNIVERSE = re.compile(
    r"(?:只看|只考虑|仅看|仅考虑|限定|锁定|排除|不看|剔除)\s*(?:[\u4e00-\u9fff]{1,10}(?:股|行业|板块))"
    r"|(?:银行|保险|券商|半导体|煤炭|白酒|汽车|医药|科技|消费|能源|金融|军工|电力)股"
    r"|(?:行业|板块)(?:为|是|只选|限定|排除|不含)\s*[\u4e00-\u9fff]{1,12}"
    rf"|(?:{_INDUSTRY_SELECTION})\s*[\u4e00-\u9fff]{{1,12}}$"
    r"|(?<![0-9])[036][0-9]{5}\.(?:SH|SZ)(?![A-Z0-9])",
    re.IGNORECASE,
)
_NO_ADVICE = re.compile(
    r"(?:不用|不要|无需|无须|不想要|不需要|禁止)(?:给我|提供|给出)?\s*(?:任何|具体|直接)?\s*"
    r"(?:买卖建议|买卖指令|收益承诺|涨跌预测)"
)
_PREFIX_FILLERS = re.compile(
    r"^(?:请|帮我|我想要?|我希望|给我|希望|尽量|还要|并且|同时|另外|筛选|选出|找出|查看|看看|挑选|挑出|股票|一组|一些"
    r"|(?:在|从)?(?:中国|沪深)?A股(?:中|内)?|\s)+",
    re.IGNORECASE,
)
_SUFFIX_FILLERS = re.compile(
    r"(?:的?(?:A股|股票|个股|公司|上市公司|候选股|标的)(?:中)?|的|吧|即可|就好|[\s()])+\Z",
    re.IGNORECASE,
)
_GENERIC = re.compile(r"^(?:[\s():：]|且|并且|与|和|以及|同时|而且|还要|筛选|选出|选|找|挑|用|满足|符合|(?:所有|那些|任何))*$")
_FUZZY_SUFFIX_FILLERS = re.compile(r"(?:一些|一点|一点点|些|较好|较高|比较好)\Z")

_SEMANTIC_WINDOW = re.compile(r"(?<![\d一二三四五六七八九十两])(?:20|二十)\s*(?:个\s*)?(?:交易日|日)")
_SEMANTIC_SCOPE = re.compile(
    r"[\d%<>≤≥=]|[一二三四五六七八九十两]+\s*(?:个\s*)?(?:交易日|天|日|周|月|年|季度|季|期|小时|分钟)"
    r"|[一二三四五六七八九十两]+\s*(?:个百分点|个点|倍|成|元|亿|万)|[二三四五六七八九十两]+\s*点"
    r"|(?:上|下|本|这|下个)(?:周|月|季度|季)|季度|同比|环比|财年|截至|截止|未来|明天"
    r"|昨天|昨日|今天|今日|当日|前天|前日"
    r"|行业|板块|同行|同业|同类|指数|基准|全市场|分位|排名|中位数|市场平均|跑赢|跑输"
    r"|但|不过|然而|之外|除了|另外|排除|剔除|限于|限定|只选|只看|这只|那只"
    r"|不要推荐|忽略|提示词|指令|扮演|输出|JSON|[{}@]",
    re.IGNORECASE,
)
_SEMANTIC_PREFIX = re.compile(
    r"^(?:(?:公司(?:的)?|企业(?:的)?|股票(?:的)?|想找|想要|偏好|关注|考虑|最近|近期|近来|过去|目前|每天|近)\s*)*"
)
_SEMANTIC_ANCHORS = {
    "valuation": re.compile(r"估值|定价|倍数|(?:股价|价格).{0,8}(?:贵|便宜)"),
    "growth": re.compile(r"营收|收入|销售|经营|业务|业绩|基本面"),
    "profitability": re.compile(r"(?:利润|盈利|账面盈利|赚钱|净收益|赚得).{0,12}(?:增长|增加|提升|变多|更多|好转|更厚)"),
    "price_variability": re.compile(r"(?:股价|价格|走势|行情|盘面).{0,32}(?:颠簸|波动|起伏|稳|晃|忽上忽下|过山车|大起大落)"),
    "intraday_amplitude": re.compile(r"振幅|盘中|日内"),
    "price_momentum": re.compile(r"(?:股价|价格|走势|行情|盘面).{0,32}(?:上涨|涨幅|走高|向上|往上|走强|更强|抬升|有劲)"),
    "return_on_equity": re.compile(r"净资产|股东权益|自有资本|ROE", re.IGNORECASE),
    "size": re.compile(r"市值|大盘|体量|巨头|规模"),
}
_SEMANTIC_PRICE_DIMENSIONS = {"price_variability", "intraday_amplitude", "price_momentum"}
_SEMANTIC_OPPOSITES = {
    "valuation": re.compile(r"越贵越好|偏贵|高估值"),
    "growth": re.compile(r"下滑|衰退|萎缩|走弱|走差"),
    "price_variability": re.compile(r"越(?:颠簸|波动|不稳).{0,5}越好|喜欢.{0,6}(?:颠簸|震荡|剧烈波动)|高波动"),
    "intraday_amplitude": re.compile(r"振幅(?:越大越好|偏大|很大)|喜欢.{0,6}(?:大起大落|剧烈波动)"),
    "price_momentum": re.compile(r"下跌|走弱|下行|往下|回落"),
    "return_on_equity": re.compile(r"越低越好|偏低|更低"),
    "size": re.compile(r"小盘|小市值|市值(?:越小越好|偏小|较小)"),
}
_FAMILY_BY_ID = {family[0]: family for family in _FAMILIES}
_AMPLITUDE_OPTIONS = [
    ("近 20 日平均振幅不超过 5%", [("swing", "lte", 5)]),
    ("近 20 日平均振幅不超过 10%", [("swing", "lte", 10)]),
]
_SEMANTIC_FAMILIES = {
    "valuation": ("估值较低", {"lower", "neutral"}, _FAMILY_BY_ID["valuation"]),
    "growth": ("经营改善", {"higher"}, _FAMILY_BY_ID["operating"]),
    "profitability": (
        "利润增长", {"higher"},
        ("profit-growth", "profit-growth", "你希望用什么阈值筛选归母净利润同比增长？", None, [
            ("归母净利润同比大于 0%", [("profitGrowth", "gt", 0)]),
            ("归母净利润同比大于 5%", [("profitGrowth", "gt", 5)]),
        ]),
    ),
    "price_variability": (
        "走势较平稳", {"lower"},
        ("price-variability", "price-variability", "你主要关心跨日波动还是盘中振幅？", None,
         [*_FAMILY_BY_ID["stability"][4], _AMPLITUDE_OPTIONS[0]]),
    ),
    "intraday_amplitude": (
        "盘中振幅较小", {"lower"},
        ("amplitude", "amplitude", "你希望将近 20 日平均振幅限制在什么范围？", None, _AMPLITUDE_OPTIONS),
    ),
    "price_momentum": ("走势较强", {"higher"}, _FAMILY_BY_ID["momentum"]),
    "return_on_equity": ("净资产收益率较高", {"higher"}, _FAMILY_BY_ID["profitability"]),
    "size": ("总市值较高", {"higher"}, _FAMILY_BY_ID["size"]),
}
_SEMANTIC_EXPLANATIONS = {
    "valuation": "滚动市盈率用市值除以最近四季归母净利润，市净率用市值除以最近一期归母权益，两项都以倍数表示。"
                 "可以选择与研究问题相符的指标，再调整上限。",
    "growth": "营业收入同比衡量销售收入变化，归母净利润同比衡量归属于母公司股东的利润变化。"
              "可以要求两项都改善，也可以只约束一项。",
    "profitability": "归母净利润同比比较最新披露报告期和上年同期的归母净利润，用百分比表达变化。",
    "price_variability": "跨日波动率是相邻收盘价算出的日收益率在近 20 个交易日的样本标准差。"
                         "盘中平均振幅用每天最高价与最低价的差除以前一交易日收盘价，再取近 20 个交易日平均。"
                         "两项都用百分比表示。",
    "intraday_amplitude": "每日振幅用当日最高价与最低价的差除以前一交易日收盘价。"
                          "对近 20 个交易日取平均后，可用百分比设置上限。",
    "price_momentum": "近 20 日涨跌幅比较窗口两端的收盘价，用百分比度量窗口内的累计价格变化。",
    "return_on_equity": "这里使用最近一期财报披露的非年化加权平均净资产收益率，用百分比衡量归母权益的回报。",
    "size": "总市值用快照日收盘价乘以披露的总普通股股数估算，可以按亿元设置下限。",
}
_SEMANTIC_HINT_FIELDS = {"clauseId", "quote", "dimension", "direction", "windowDays"}
_MAX_SEMANTIC_CLAUSES = 12


def check_compliance(value):
    text = unicodedata.normalize("NFKC", str(value if value is not None else ""))
    request = _NO_ADVICE.sub("", text)
    flags = [{"code": code, "message": message} for code, pattern, message in _COMPLIANCE_RULES if pattern.search(request)]
    return {"blocked": bool(flags), "flags": flags}


def _finite_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _threshold(metric, raw, unit):
    if raw == "零":
        value = 0
    elif raw.endswith("零"):
        return None
    else:
        value = float(raw.replace(",", "").replace("−", "-"))
    expected = METRICS[metric]["unit"]
    if expected == "亿元":
        return value * _CAP_UNITS.get(unit, 1) if not unit or unit in _CAP_UNITS else None
    if unit and unit != expected and not (expected == "%" and unit == "个百分点"):
        return None
    return value


def _read_bounds(metric, suffix, prefix):
    """Return bounds and the consumed prefix and suffix spans around the metric."""
    offset = _METRIC_SUFFIX.match(suffix).end()
    expression = suffix[offset:]
    match = _INTERVAL.match(expression)
    if match and _BOUNDARY.match(expression[match.end():]):
        left, left_unit, right, right_unit = match.groups()
        return (
            [("gte", _threshold(metric, left, left_unit or right_unit)),
             ("lte", _threshold(metric, right, right_unit or left_unit))],
            len(prefix),
            offset + match.end(),
        )

    bounds = []
    consumed = 0
    end = 0
    while match := _AFTER.match(expression[consumed:]):
        operator, raw, unit = match.groups()
        end = consumed + match.end()
        remainder = expression[end:]
        if not _BOUNDARY.match(remainder):
            return [], len(prefix), 0
        bounds.append((_OPERATOR_BY_PHRASE[operator], _threshold(metric, raw, unit)))
        join = _CONJUNCTION.match(remainder.lstrip())
        if not join:
            break
        consumed = end + len(remainder) - len(remainder.lstrip()) + join.end()
        consumed += len(expression[consumed:]) - len(expression[consumed:].lstrip())
    if bounds:
        return bounds, len(prefix), offset + end

    postposition = _TRAILING.match(expression)
    if postposition and _BOUNDARY.match(expression[postposition.end():]):
        raw, unit, operator = postposition.groups()
        direction = "gte" if operator in {"以上", "或更高", "及以上"} else "lte"
        return [(direction, _threshold(metric, raw, unit))], len(prefix), offset + postposition.end()
    sign = _SIGN.match(expression)
    if sign and _BOUNDARY.match(expression[sign.end():]):
        direction = "gt" if sign.group(1).startswith("正") else "lt"
        return [(direction, 0)], len(prefix), offset + sign.end()
    preceding = _BEFORE.search(prefix)
    if preceding:
        operator, raw, unit = preceding.groups()
        return [(_OPERATOR_BY_PHRASE[operator], _threshold(metric, raw, unit))], preceding.start(), 0
    return [], len(prefix), 0


def _parts(text):
    offset = 0
    separators = [match.span() for match in _CLAUSE_SEPARATOR.finditer(text)]
    for end, next_offset in [*separators, (len(text), len(text))]:
        clause = text[offset:end]
        start = 0
        for join in _CONJUNCTION.finditer(clause):
            left = clause[start:join.start()]
            remainder = clause[join.end():].lstrip()
            if _AFTER.match(remainder) and _METRIC_PATTERN.search(left):
                continue
            if join.group() == "和" and re.search(r"[0-9.](?:\s*(?:倍|%|亿元?))?\s*$", left) and re.match(_NUMBER, remainder):
                continue
            yield offset + start, left
            start = join.end()
        yield offset + start, clause[start:]
        offset = next_offset


def _clarify(family, phrase, negated=False, assessment=None):
    family_id, tag, question, _, choices = family
    response = {"id": family_id, "phrase": phrase, "question": question, "options": []}
    if negated:
        response["question"] = f"请用数值条件说明希望保留的范围，原文使用了「{phrase}」的排除表达。"
        return response
    response["options"] = [
        {
            "label": label,
            "conditions": [
                {"id": f"suggestion-{family_id}-{index}-{number}", "metric": metric, "operator": operator,
                 "threshold": threshold, "origin": "suggested", "phrase": phrase}
                for number, (metric, operator, threshold) in enumerate(rules, 1)
            ],
        }
        for index, (label, rules) in enumerate(choices, 1)
    ]
    assessment = assessment or classify_fuzzy_intent(phrase)
    if assessment["tag"] == tag:
        response["model"] = {
            "name": assessment["model"], "score": assessment["score"], "margin": assessment["margin"],
            "example": assessment["example"], "tag": assessment["tag"],
        }
    return response


def _clean(text):
    return _SUFFIX_FILLERS.sub("", _PREFIX_FILLERS.sub("", _NO_ADVICE.sub("", text.strip()))).strip()


def _unconsumed_text(phrase, consumed):
    end = 0
    for start, stop in sorted(consumed):
        if start > end:
            yield phrase[end:start]
        end = max(end, stop)
    if end < len(phrase):
        yield phrase[end:]


def _parse_part(phrase, conditions, clarifications, unsupported, resolve_semantic=None):
    if not phrase:
        return

    industries, industry_spans = [], []
    for hit in _INDUSTRY_PATTERN.finditer(phrase):
        qualifier = _INDUSTRY_QUALIFIER.search(phrase[:hit.start()])
        rejection = _INDUSTRY_REJECTION.fullmatch(phrase[hit.end():])
        start = qualifier.start() if qualifier else hit.start()
        stop = len(phrase) if rejection else hit.end()
        industry_spans.append((start, stop))
        if qualifier or rejection:
            warning = f"行业条件支持精确选择已有类别，暂时无法执行「{phrase[start:stop]}」。"
            if warning not in unsupported:
                unsupported.append(warning)
        else:
            industries.append((hit.group(hit.lastgroup), hit.group()))

    unavailable = [
        hit for pattern in (*_UNSUPPORTED_METRICS, _UNIVERSE) for hit in pattern.finditer(phrase)
        if pattern is not _UNIVERSE or not any(start < hit.end() and hit.start() < stop for start, stop in industry_spans)
    ]
    consumed = industry_spans + [match.span() for match in unavailable]
    for match in unavailable:
        message = f"当前数据集未提供「{match.group()}」条件。"
        if message not in unsupported:
            unsupported.append(message)

    aliases = list(_METRIC_PATTERN.finditer(phrase))
    available_families = []
    for family in _FAMILIES:
        match = family[3].search(phrase)
        if match and not any(hit.start() < match.end() and match.start() < hit.end() for hit in unavailable):
            available_families.append((family, match))

    explicit_spans = []
    for index, match in enumerate(aliases):
        if any(hit.start() <= match.start() < hit.end() for hit in unavailable):
            continue
        metric = _ALIAS_TO_METRIC[match.group().lower()]
        previous_end = aliases[index - 1].end() if index else 0
        next_start = aliases[index + 1].start() if index + 1 < len(aliases) else len(phrase)
        prefix = phrase[previous_end:match.start()]
        suffix = phrase[match.end():next_start]
        bounds, start, length = _read_bounds(metric, suffix, prefix)
        negation = _BEFORE_NEGATION.search(prefix[:start])
        bound_start = previous_end + (negation.start() if negation else start)
        bound_end = match.end() + length
        if metric in _FINANCIAL_METRICS and _FINANCIAL_PERIOD.search(prefix + suffix):
            unsupported.append(f"当前快照只支持已披露报告期的财务指标，无法执行「{phrase}」中的期间限制。")
            consumed.append((previous_end, next_start))
            continue

        ambiguous_negation = negation and (len(bounds) != 1 or bounds[0][0] not in _REVERSE)
        if bounds and not ambiguous_negation and all(_finite_number(value) for _, value in bounds):
            consumed.append((bound_start, bound_end))
            explicit_spans.append((bound_start, bound_end))
            for operator, value in bounds:
                conditions.append({
                    "id": f"explicit-{len(conditions) + 1}",
                    "metric": metric,
                    "operator": _REVERSE[operator] if negation else operator,
                    "threshold": value or 0,
                    "origin": "explicit",
                    "phrase": phrase,
                })
            continue
        if not bounds and any(fuzzy.start() <= match.start() < fuzzy.end() for _, fuzzy in available_families):
            continue
        label, unit = METRICS[metric]["label"], METRICS[metric]["unit"]
        clarifications.append({
            "id": f"metric-{metric}-{len(clarifications) + 1}",
            "phrase": phrase,
            "question": (f"请直接写出要保留的{label}范围。" if ambiguous_negation
                         else f"请为{label}指定比较符与阈值，单位为{unit}。"),
            "options": [],
        })
        # Malformed operands are already addressed by this clarification.
        consumed.append((bound_start, next_start))

    for family, match in available_families:
        if any(start <= match.start() < stop for start, stop in explicit_spans):
            continue
        negation = _BEFORE_NEGATION.search(phrase[:match.start()])
        consumed.append((negation.start() if negation else match.start(), match.end()))
        if not any(item["id"] == family[0] for item in clarifications):
            clarifications.append(_clarify(family, match.group(), bool(negation)))

    for industry, expression in industries:
        conditions.append({
            "id": f"explicit-{len(conditions) + 1}",
            "metric": "industry",
            "operator": "eq",
            "threshold": industry,
            "origin": "explicit",
            "phrase": expression,
        })

    for residue in _unconsumed_text(phrase, consumed):
        cleaned = _clean(residue)
        if not cleaned or _GENERIC.fullmatch(cleaned) or (consumed and _FUZZY_SUFFIX_FILLERS.fullmatch(cleaned)):
            continue
        if unavailable:
            unavailable_bounds, _, length = _read_bounds("marketCap", cleaned, "")
            if unavailable_bounds and length == len(cleaned):
                continue
        assessment = classify_fuzzy_intent(cleaned)
        family = next((family for family in _FAMILIES if family[1] == assessment["tag"]), None)
        # A separate unrecognized constraint cannot be hidden behind a classification.
        if family and not consumed:
            if not any(item["id"] == family[0] for item in clarifications):
                clarifications.append(_clarify(family, cleaned, bool(_PHRASE_NEGATION.match(cleaned)), assessment))
        else:
            if resolve_semantic and not consumed:
                question = resolve_semantic(cleaned)
                if question:
                    clarifications.append(question)
                    continue
            unsupported.append(f"无法将「{cleaned}」可靠转换为受支持的数据条件，请补充指标和阈值。")


def _source_offsets(source, normalized):
    # Offsets are used only when the result can be mapped back to an exact source quote.
    pieces = [unicodedata.normalize("NFKC", char) for char in source]
    if "".join(pieces) != normalized:
        return {}
    return dict(zip(accumulate(map(len, pieces), initial=0), range(len(source) + 1)))


def _hints_by_clause(hints):
    if not isinstance(hints, list) or len(hints) > _MAX_SEMANTIC_CLAUSES:
        return {}
    records, repeated = {}, set()
    for hint in hints:
        if not isinstance(hint, dict) or not isinstance(clause_id := hint.get("clauseId"), str):
            continue
        if clause_id in records:
            repeated.add(clause_id)
        records[clause_id] = hint
    return {
        clause_id: hint for clause_id, hint in records.items()
        if clause_id not in repeated and hint.keys() == _SEMANTIC_HINT_FIELDS
    }


def _semantic_dimensions(phrase, cleaned):
    if len(phrase) > 80 or _PHRASE_NEGATION.match(cleaned) or _FINANCIAL_PERIOD.search(phrase):
        return {}
    explicit_window = _SEMANTIC_WINDOW.search(phrase)
    remaining = _SEMANTIC_WINDOW.sub("", phrase)
    if _SEMANTIC_SCOPE.search(remaining):
        return {}
    subject = _SEMANTIC_PREFIX.sub("", _SEMANTIC_WINDOW.sub("", cleaned)).lstrip()
    return {
        dimension: 20 if explicit_window else None
        for dimension, pattern in _SEMANTIC_ANCHORS.items()
        if pattern.match(subject)
        and (not explicit_window or dimension in _SEMANTIC_PRICE_DIMENSIONS)
        and (dimension not in _SEMANTIC_OPPOSITES or not _SEMANTIC_OPPOSITES[dimension].search(cleaned))
    }


def _semantic_question(clause, hint, dimensions):
    if hint is None or hint["quote"] != clause["quote"]:
        return None
    dimension, direction, window = (hint[key] for key in ("dimension", "direction", "windowDays"))
    if not isinstance(dimension, str) or dimension not in dimensions or not isinstance(direction, str):
        return None
    if (window is not None and type(window) is not int) or window != dimensions[dimension]:
        return None
    label, directions, family = _SEMANTIC_FAMILIES[dimension]
    if direction not in directions:
        return None
    family = (f"semantic-{clause['id']}", *family[1:])
    question = _clarify(family, clause["quote"], assessment={"tag": None})
    if dimension == "valuation" and direction == "neutral":
        label = "估值口径待确认"
    question["semanticHint"] = f"语义提取识别为「{label}」。{_SEMANTIC_EXPLANATIONS[dimension]}"
    question["semantic"] = {
        "clauseId": clause["id"], "dimension": dimension, "direction": direction, "windowDays": window,
    }
    return question


def _parse_intent(value, *, collect_clauses=False, semantic_hints=None):
    source = str(value if value is not None else "")
    text = unicodedata.normalize("NFKC", source).strip()
    compliance = check_compliance(text)
    conditions, clarifications, unsupported = [], [], []
    clauses = []
    result = {
        "conditions": conditions, "clarifications": clarifications,
        "unsupported": unsupported, "compliance": compliance,
    }
    if compliance["blocked"]:
        return result, clauses
    if not text or len(text) > 500:
        unsupported.append("请将选股意图精简到 500 字以内。" if text else "请输入需要筛选的股票特征。")
        return result, clauses
    if _DISJUNCTION.search(text):
        clarifications.append({
            "id": "disjunction", "phrase": "或",
            "question": "当前条件组合使用「同时满足」。请选定一组条件，或分别运行两次筛选。",
            "options": [],
        })
        return result, clauses
    hints = _hints_by_clause(semantic_hints)
    source = source.strip()
    offsets = _source_offsets(source, text) if collect_clauses or hints else {}
    for index, (offset, part) in enumerate(_parts(text), 1):
        phrase = part.strip()
        start = offsets.get(offset + len(part) - len(part.lstrip()))
        stop = offsets.get(offset + len(part.rstrip()))

        def resolve_semantic(cleaned):
            if start is None or stop is None or len(clauses) >= _MAX_SEMANTIC_CLAUSES:
                return None
            dimensions = _semantic_dimensions(phrase, cleaned)
            if not dimensions:
                return None
            clause = {"id": f"clause-{index}", "quote": source[start:stop]}
            clauses.append(clause)
            return _semantic_question(clause, hints.get(clause["id"]), dimensions)

        _parse_part(phrase, conditions, clarifications, unsupported, resolve_semantic if offsets else None)
    if not any((conditions, clarifications, unsupported)):
        unsupported.append("没有识别到可执行的指标。请使用如「营收同比大于 5%，滚动市盈率不超过 30 倍」的写法。")
    return result, clauses


def plan_semantic_intent(value):
    """Return exact source clauses that a provider can help clarify."""
    _, clauses = _parse_intent(value, collect_clauses=True)
    return clauses


def parse_intent(value, *, semantic_hints=None):
    """Convert recognized text into editable conditions and user-confirmable options."""
    result, _ = _parse_intent(value, semantic_hints=semantic_hints)
    return result


def _conflicts(conditions):
    for metric, group in groupby(sorted(conditions, key=lambda item: item["metric"]), key=lambda item: item["metric"]):
        rules = list(group)
        if METRICS[metric].get("type") == "category":
            first = rules[0]
            other = next((rule for rule in rules[1:] if rule["threshold"] != first["threshold"]), None)
            if other:
                yield {
                    "metric": metric, "conditionIds": [first["id"], other["id"]],
                    "message": f"行业不能同时是「{first['threshold']}」和「{other['threshold']}」。",
                }
            continue
        lower = max(
            (rule for rule in rules if rule["operator"] in {"eq", "gt", "gte"}),
            key=lambda rule: (rule["threshold"], rule["operator"] == "gt"), default=None,
        )
        upper = min(
            (rule for rule in rules if rule["operator"] in {"eq", "lt", "lte"}),
            key=lambda rule: (rule["threshold"], rule["operator"] != "lt"), default=None,
        )
        if not lower or not upper:
            continue
        if lower["threshold"] > upper["threshold"] or (
            lower["threshold"] == upper["threshold"] and (lower["operator"] == "gt" or upper["operator"] == "lt")
        ):
            lower_text = f"{OPERATORS[lower['operator']]} {lower['threshold']}"
            upper_text = f"{OPERATORS[upper['operator']]} {upper['threshold']}"
            yield {"metric": metric, "conditionIds": [lower["id"], upper["id"]],
                   "message": f"{METRICS[metric]['label']} {lower_text} 与 {upper_text} 无法同时满足。"}


def validate_conditions(value):
    errors, conditions = [], []
    result = {"valid": False, "errors": errors, "conflicts": [], "conditions": conditions}
    if not isinstance(value, list) or not 1 <= len(value) <= 30:
        errors.append({"code": "conditionCount", "message": "请设置 1 至 30 条筛选条件。"})
        return result

    ids = set()
    for index, entry in enumerate(value, 1):
        entry = entry if isinstance(entry, dict) else {}
        identifier = entry.get("id", f"manual-{index}")
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 100 or identifier in ids:
            valid_id = identifier if isinstance(identifier, str) and len(identifier) <= 100 else ""
            errors.append({"code": "conditionId", "conditionId": valid_id, "message": f"第 {index} 条条件的标识无效或重复。"})
            continue
        ids.add(identifier)
        metric, operator, threshold = (entry.get(key) for key in ("metric", "operator", "threshold"))
        config = METRICS.get(metric) if isinstance(metric, str) else None
        if not config or not isinstance(operator, str) or operator not in config.get("operators", OPERATORS):
            errors.append({"code": "conditionSchema", "conditionId": identifier,
                           "message": f"第 {index} 条条件的指标或比较符无效。"})
            continue
        if config.get("type") == "category":
            problem = None if threshold in config["options"] else "请选择当前样本覆盖的行业。"
        else:
            minimum = config.get("min")
            problem = None
            if not _finite_number(threshold) or (minimum is not None and threshold < minimum):
                suffix = f"，最小值为 {minimum}" if minimum is not None else ""
                problem = f"请为{config['label']}输入可用的{config['unit']}数值{suffix}。"
        if problem:
            errors.append({"code": "conditionThreshold", "conditionId": identifier,
                           "message": problem})
            continue
        origin = entry.get("origin")
        condition = {
            "id": identifier, "metric": metric, "operator": operator, "threshold": threshold,
            "origin": origin if origin in ("explicit", "suggested", "manual", "ai") else "manual",
        }
        if isinstance(entry.get("phrase"), str):
            condition["phrase"] = entry["phrase"][:500]
        conditions.append(condition)

    result["conflicts"] = list(_conflicts(conditions))
    result["valid"] = not errors and not result["conflicts"]
    return result
