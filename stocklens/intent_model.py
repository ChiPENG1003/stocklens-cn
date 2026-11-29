"""Small, locally trained character n-gram intent classifier."""

import re
import unicodedata
from collections import Counter, defaultdict
from math import log, sqrt


CORPUS = {
    "growth": [
        "经营改善",
        "基本面回暖",
        "生意越做越好",
        "公司业绩好转",
        "盈利能力同比改善",
        "希望营收和利润在增长",
        "业绩同比变好",
        "营业收入上升",
        "最近财报有增长",
        "净利润修复",
        "收入增长稳健",
        "主营业务增长",
        "赚钱比去年多",
        "业绩复苏",
        "经营状况转好",
        "财务状况回暖",
        "增收也增利",
        "净利润增长明显",
        "财务表现改善",
        "企业经营逐步向好",
        "利润增速开始回升",
        "营收同比加快",
        "从经营低谷恢复增长"
    ],
    "value": [
        "估值合理",
        "股价相对盈利便宜",
        "市盈率不高",
        "市净率偏低",
        "估值低一些",
        "相对来说不贵",
        "盈利定价便宜",
        "价格不要透支太多",
        "给的估值便宜一点",
        "看起来有估值折价",
        "估值在合理区间",
        "别给太高的盈利倍数",
        "价值洼地",
        "低估值便宜股",
        "估值有吸引力",
        "公司定价划算",
        "盈利对应的价格不贵",
        "估值能低一点",
        "不要定价太贵",
        "愿意用合理价格买公司盈利",
        "公司价格低于合理估值"
    ],
    "stable": [
        "走势相对稳定",
        "股价波动较小",
        "近来走得平稳",
        "不要大起大落",
        "股价不太颠簸",
        "最近价格上下浮动不大",
        "走得稳一点",
        "近期价格相对平稳",
        "尽量低波动",
        "股价振幅不大",
        "短期没有剧烈波动",
        "盘面起伏小一些",
        "走势四平八稳",
        "价格涨跌幅度较小",
        "行情走势比较稳健",
        "价格别忽上忽下",
        "不喜欢过山车走势",
        "走势更平稳",
        "股价波幅收窄",
        "股价走势平缓一些",
        "价格不要剧烈起伏",
        "股价走得挺稳",
        "走势一路稳稳当当",
        "股价走得比较稳",
        "最近走得很稳当",
        "股价的波动率偏低",
        "价格起伏小"
    ],
    "momentum": [
        "近期走势走强",
        "最近股价涨得好",
        "价格呈上升趋势",
        "短期涨幅靠前",
        "希望股价近期上涨",
        "最近相对强势",
        "走势有上行动量",
        "有一定的价格动量",
        "股价近来持续上涨",
        "短期走势强一些",
        "最近一个月表现领先",
        "最近价格向上走",
        "过去一段时间涨得多",
        "近期收益率好一些",
        "希望现阶段有上涨趋势",
        "过去一个月股价走高",
        "短线趋势偏强",
        "过去一个月涨幅较靠前",
        "价格走势继续上攻"
    ],
    "roe": [
        "净资产收益率高",
        "股东权益回报较好",
        "希望净资产回报率高些",
        "ROE表现出色",
        "净资产赚得多",
        "对股东权益的回报要好",
        "用自有资本赚得多",
        "权益资本收益率较高",
        "股东投入资本的回报高",
        "净资产利用效率高",
        "看重净资产收益率",
        "资本回报效率好",
        "用好股东的钱赚钱",
        "净资产获利能力较强",
        "权益资金回报高一些",
        "用自有资本赚取更多利润",
        "净资产创造的利润较高",
        "股东资本的收益高"
    ],
    "size": [
        "公司市值比较大",
        "偏好大盘股",
        "关注大型上市公司",
        "总市值规模较高",
        "选大盘蓝筹",
        "规模比较大的公司",
        "市值体量大",
        "找大市值企业",
        "只看巨头公司",
        "想要大型股",
        "市值不要太小",
        "大盘股为主",
        "公司总市值大些",
        "股票规模偏大盘",
        "选择体量靠前的上市公司",
        "市值较高的上市企业",
        "大盘公司",
        "市值够大"
    ],
    "abstain": [
        "总资产回报率高",
        "ROA不错",
        "总资产收益率较高",
        "股东权益绝对金额高",
        "股东权益很低",
        "股东数量有变化",
        "估值波动平稳",
        "市盈率波动不大",
        "估值偏高也可以",
        "希望估值很高",
        "选择小市值股票",
        "偏好小盘股",
        "利润很稳定没有增长",
        "营收变化幅度小",
        "现金股利增长快",
        "分红除权以后价格如何",
        "明天股价会上涨吗",
        "未来股价保证上涨",
        "分析股票买卖点",
        "近期汇率偏强",
        "可能涉及多个指标",
        "股价波动大一点",
        "走势异常剧烈",
        "业绩正在下滑",
        "喜欢价格忽上忽下",
        "享受大起大落的走势",
        "股价震荡幅度越大越好",
        "净资产的账面金额",
        "每股净资产数值"
    ]
}

INTENT_MODEL = {
    "id": "char-tfidf-v1",
    "examples": sum(map(len, CORPUS.values())),
    "minimumScore": 0.19,
    "minimumMargin": 0.055,
}

_FILLERS = re.compile(r"我想|希望|最好|想找|选一些|找一些|考虑|尽量|的股票")
_WORDS = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]+|[a-z]+")
_MULTI_CLAUSE = re.compile(r"并且|同时|以及|或者|[。；;，,、]")
_ROA = re.compile(r"总资产(?:回报|报酬|收益)率|\bROA\b", re.IGNORECASE | re.ASCII)
_HIGH_VOLATILITY = re.compile(r"高波动|剧烈波动|大幅波动|波动率?(?:很大|越大|偏高)|振幅(?:很大|越大|偏高)")
_NEGATION = re.compile(r"不要|不想|不愿|不能|避免|排除|没有|拒绝|别|无")


def _features(text):
    normalized = _FILLERS.sub(" ", unicodedata.normalize("NFKC", text).lower())
    return dict.fromkeys(
        word[start:start + size]
        for word in _WORDS.findall(normalized)
        for start in range(len(word))
        for size in range(1, min(3, len(word) - start) + 1)
    )


def _vectorize(grams, frequency, document_count):
    length_weights = (0, 0.45, 1, 0.8)
    weights = {
        gram: length_weights[len(gram)] * (log((document_count + 1) / (frequency[gram] + 1)) + 1)
        for gram in grams
    }
    norm = sqrt(sum(weight * weight for weight in weights.values()))
    return {gram: weight / norm for gram, weight in weights.items()}


def _train():
    documents = [(tag, phrase, _features(phrase)) for tag, phrases in CORPUS.items() for phrase in phrases]
    frequency = Counter(gram for _, _, grams in documents for gram in grams)
    prototypes = [
        (tag, phrase, _vectorize(grams, frequency, len(documents))) for tag, phrase, grams in documents
    ]
    return frequency, prototypes


_FREQUENCY, _PROTOTYPES = _train()


def classify_fuzzy_intent(fragment):
    """Classify one clause and abstain when its cosine evidence is weak."""
    result = {"tag": None, "score": 0, "margin": 0, "example": None, "model": INTENT_MODEL["id"]}
    if not isinstance(fragment, str) or not fragment.strip():
        return {**result, "reason": "empty"}
    if len(fragment) > 80:
        return {**result, "reason": "too-long"}
    clause = unicodedata.normalize("NFKC", fragment).strip().rstrip("。！？!?")
    if _MULTI_CLAUSE.search(clause):
        return {**result, "reason": "multi-clause"}
    if _ROA.search(clause) or (_HIGH_VOLATILITY.search(clause) and not _NEGATION.search(clause)):
        return {**result, "reason": "out-of-scope"}

    vector = _vectorize(_features(clause), _FREQUENCY, len(_PROTOTYPES))
    if not vector:
        return {**result, "reason": "empty"}
    candidates = defaultdict(list)
    for tag, example, prototype in _PROTOTYPES:
        score = min(1, sum(weight * prototype.get(gram, 0) for gram, weight in vector.items()))
        candidates[tag].append((score, example))

    category_scores = []
    for tag, matches in candidates.items():
        matches.sort(key=lambda item: item[0], reverse=True)
        score = sum(weight * match[0] for weight, match in zip((0.6, 0.25, 0.15), matches))
        category_scores.append((score, tag, matches[0][1]))
    category_scores.sort(key=lambda item: item[0], reverse=True)
    (score, tag, example), (runner_up, _, _) = category_scores[:2]
    margin = score - runner_up
    result.update(score=score, margin=margin)
    if score < INTENT_MODEL["minimumScore"]:
        return {**result, "reason": "low-score"}
    if tag == "abstain":
        return {**result, "reason": "out-of-scope"}
    if margin < INTENT_MODEL["minimumMargin"]:
        return {**result, "reason": "ambiguous"}
    return {**result, "tag": tag, "example": example, "reason": "classified"}
