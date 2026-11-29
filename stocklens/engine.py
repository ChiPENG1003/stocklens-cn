"""Deterministic stock screening over a dated, traceable data snapshot."""

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import operator
import re
from urllib.parse import urlsplit

from .intent import INDUSTRIES, METRICS, validate_conditions


SHANGHAI_TIME = timezone(timedelta(hours=8))
UNIX_EPOCH = date(1970, 1, 1)
FINANCIAL_METRICS = {"revenueGrowth", "profitGrowth", "roe"}
INDUSTRY_SOURCE_ID = "stocklens-industry-method"
INDUSTRY_SOURCE = {
    "title": "StockLens 样本行业标签",
    "provider": "StockLens",
    "url": "https://github.com/ChiPENG1003/stocklens-cn/blob/main/data/SOURCES.md#行业标签",
    "section": "行业标签",
}
COUNTS = {"matched": 0, "excluded": 0, "unknown": 0, "total": 0}
COMPARISONS = {
    "gt": operator.gt, "gte": operator.ge, "lt": operator.lt,
    "lte": operator.le, "eq": operator.eq,
}
DATA_REASONS = {
    "missing": ("missing", "缺少该条件所需的数据。"),
    "stale": ("stale", "数据已超过该条件允许的时效。"),
    "conflict": ("conflict", "数据源之间存在尚未解决的冲突。"),
    "error": ("source-error", "数据源调用失败。"),
    "failed": ("source-error", "数据源调用失败。"),
    "unavailable": ("source-error", "数据源暂不可用。"),
    "invalid": ("untraceable", "数据未通过完整性校验。"),
}


def parse_date(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def is_source_url(value):
    if not is_text(value) or any(character.isspace() for character in value):
        return False
    try:
        url = urlsplit(value)
        return bool(url.hostname and url.scheme in {"http", "https"} and
                    url.username is None and url.password is None)
    except ValueError:
        return False


def status_reason(record, status, default):
    known_status = status if isinstance(status, str) else "invalid"
    code, fallback = DATA_REASONS.get(known_status, DATA_REASONS[default])
    reason = record.get("reason")
    return code, reason if is_text(reason) else fallback


def inspect_snapshot(snapshot, as_of=None):
    """Check the dataset and cutoff before evaluating any supplied rule."""
    if not isinstance(snapshot, dict):
        return {"ok": False, "code": "snapshot-missing", "error": "尚未载入数据快照。"}
    if snapshot.get("status") not in (None, "ok"):
        reason = snapshot.get("reason")
        return {
            "ok": False,
            "code": "snapshot-error",
            "error": reason if is_text(reason) else "快照来源异常，暂无法执行筛选。",
        }

    if as_of is None:
        as_of = datetime.now(SHANGHAI_TIME).date().isoformat()
    data_date = parse_date(snapshot.get("asOf"))
    evaluation_date = parse_date(as_of)
    if data_date is None or evaluation_date is None:
        return {"ok": False, "code": "invalid-date", "error": "快照或核验日期无效。"}
    if data_date > evaluation_date:
        return {"ok": False, "code": "snapshot-future", "error": "快照晚于核验日期，无法执行筛选。"}

    stocks = snapshot.get("stocks")
    if not isinstance(stocks, list) or not stocks:
        return {"ok": False, "code": "empty-universe", "error": "快照没有可筛选的股票。"}
    symbols = set()
    for stock in stocks:
        if not isinstance(stock, dict) or not is_text(stock.get("symbol")) or not is_text(stock.get("name")):
            return {"ok": False, "code": "invalid-stock", "error": "快照内有股票缺少名称或证券代码。"}
        if stock["symbol"] in symbols:
            return {"ok": False, "code": "duplicate-symbol", "error": "快照内存在重复证券代码。"}
        symbols.add(stock["symbol"])

    age_days = (evaluation_date - data_date).days
    return {
        "ok": True,
        "asOf": snapshot["asOf"],
        "checkedOn": as_of,
        "dataDate": (data_date - UNIX_EPOCH).days * 86_400_000,
        "ageDays": age_days,
        "historical": age_days > 0 or snapshot.get("mode") in ("archive", "archived", "historical"),
    }


def snapshot_key(snapshot):
    """Fingerprint the loaded content once when the caller can reuse its version."""
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(encoded.encode("utf-8")).hexdigest()


def linked_source_problem(evidence, sources, data_date):
    """Treat each declared link as part of the metric's evidence contract."""
    primary_id = evidence.get("source")
    source_ids = evidence.get("sourceIds", [])
    if not isinstance(source_ids, list) or any(not is_text(source_id) for source_id in source_ids):
        return "untraceable", "来源依赖清单无效。"
    if primary_id is not None and not is_text(primary_id):
        return "untraceable", "主来源标识无效。"

    required_ids = list(dict.fromkeys([primary_id, *source_ids])) if primary_id else source_ids
    for source_id in required_ids:
        source = sources.get(source_id)
        if not isinstance(source, dict):
            return "untraceable", f"缺少依赖来源 {source_id} 的记录。"
        label = source.get("title") or source.get("provider") or source_id
        status = source.get("status")
        if status not in (None, "ok"):
            code, reason = status_reason(source, status, "error")
            return code, f"依赖来源「{label}」：{reason}"
        if not is_source_url(source.get("url")):
            return "untraceable", f"依赖来源「{label}」缺少有效的出处链接。"
        if "asOf" in source or "availableAt" in source:
            source_date = parse_date(source.get("asOf")) if "asOf" in source else None
            available_date = parse_date(source.get("availableAt")) if "availableAt" in source else source_date
            invalid_period = "asOf" in source and source_date is None
            if invalid_period or available_date is None or (source_date is not None and available_date < source_date):
                return "untraceable", f"依赖来源「{label}」的时点无效。"
            if available_date > data_date:
                return "future", f"依赖来源「{label}」晚于快照日期。"
    return None


def industry_evidence(stock, data_date):
    label = stock.get("industry")
    return {
        "value": label,
        "unit": METRICS["industry"]["unit"],
        "asOf": data_date.isoformat(),
        "field": "stocks[].industry",
        "method": "按本项目为样本标注的单一行业类别进行精确匹配。",
        "raw": {"symbol": stock["symbol"], "label": label},
        "source": INDUSTRY_SOURCE_ID,
    }


def rule_result(condition, sources, stock, data_date):
    metric = condition["metric"]
    metrics = stock.get("metrics")
    if metric == "industry":
        record = industry_evidence(stock, data_date)
    else:
        record = metrics.get(metric) if isinstance(metrics, dict) else None
    evidence = record if isinstance(record, dict) else None
    primary_id = evidence.get("source") if evidence is not None else None
    source = sources.get(primary_id) if is_text(primary_id) else None

    def unknown(code, reason):
        return {
            "condition": condition, "status": "unknown", "reasonCode": code,
            "reason": reason, "evidence": evidence, "source": source,
        }

    if evidence is None:
        return unknown(*DATA_REASONS["missing"])
    status = evidence.get("status")
    if status not in (None, "ok"):
        return unknown(*status_reason(evidence, status, "invalid"))
    if problem := linked_source_problem(evidence, sources, data_date):
        return unknown(*problem)

    value = evidence.get("value")
    category = METRICS[metric].get("type") == "category"
    if value is None or (category and value == ""):
        return unknown(*DATA_REASONS["missing"])
    if category and value not in INDUSTRIES:
        return unknown("untraceable", "行业标签不在样本支持的分类中。")
    if not category and (type(value) not in (int, float) or
                         isinstance(value, float) and not math.isfinite(value)):
        return unknown(*DATA_REASONS["invalid"])

    reporting_date = parse_date(evidence.get("asOf"))
    source_url = source.get("url") if isinstance(source, dict) else evidence.get("url")
    if (reporting_date is None or not is_text(evidence.get("unit")) or
            not is_text(evidence.get("field")) or evidence.get("raw") is None or not is_source_url(source_url)):
        return unknown("untraceable", "缺少时点、单位、原始字段或可访问的数据出处。")
    if evidence["unit"] != METRICS[metric]["unit"]:
        return unknown("untraceable", "数据单位与条件单位不一致，无法直接比较。")
    if reporting_date > data_date:
        return unknown("future", "数据时点晚于快照日期。")

    is_financial = metric in FINANCIAL_METRICS
    if "availableAt" in evidence or is_financial:
        available_date = parse_date(evidence.get("availableAt"))
        if available_date is None or available_date < reporting_date:
            return unknown("untraceable", "缺少有效的财务披露日期或数据可用日期。")
        if available_date > data_date:
            return unknown("future", "该数据在快照日期之后才对外披露。")

    max_age = evidence.get("maxAgeDays")
    if max_age is None:
        max_age = 183 if is_financial else 0
    if type(max_age) is not int or max_age < 0:
        return unknown("untraceable", "该字段的时效口径无效。")
    if (data_date - reporting_date).days > max_age:
        return unknown(*DATA_REASONS["stale"])
    if metric == "peTtm" and value <= 0:
        return unknown("missing", "市盈率 TTM 非正，无法用于此估值比较。")

    passed = COMPARISONS[condition["operator"]](value, condition["threshold"])
    outcome = "pass" if passed else "fail"
    if category:
        reason = f"行业标签为「{value}」。" if passed else f"行业标签为「{value}」，与所选行业不同。"
    else:
        reason = "达到筛选阈值。" if passed else "未达到筛选阈值。"
    return {
        "condition": condition, "status": outcome, "reasonCode": outcome,
        "reason": reason, "evidence": evidence, "source": source,
    }


def run_screen(snapshot, conditions, as_of=None, snapshot_id=None):
    """Apply AND logic while retaining every rule's evidence and status."""
    inspection = inspect_snapshot(snapshot, as_of)
    if not inspection["ok"]:
        return {**inspection, "rows": [], "counts": COUNTS.copy()}

    validation = validate_conditions(conditions)
    if not validation["valid"] or not validation["conditions"]:
        return {
            "ok": False, "code": "invalid-conditions",
            "error": "请先修正条件冲突或添加至少一项有效条件。",
            "validation": validation, "rows": [], "counts": COUNTS.copy(),
        }

    data_date = date.fromisoformat(inspection["asOf"])
    sources = snapshot.get("sources")
    if not isinstance(sources, dict):
        sources = {}
    if any(condition["metric"] == "industry" for condition in validation["conditions"]):
        sources = {**sources, INDUSTRY_SOURCE_ID: INDUSTRY_SOURCE}
    counts = {**COUNTS, "total": len(snapshot["stocks"])}
    rows = []
    for stock in snapshot["stocks"]:
        rules = [
            rule_result(condition, sources, stock, data_date)
            for condition in validation["conditions"]
        ]
        outcomes = {rule["status"] for rule in rules}
        status = "excluded" if "fail" in outcomes else "unknown" if "unknown" in outcomes else "matched"
        counts[status] += 1
        rows.append({**stock, "status": status, "rules": rules})

    inspection.pop("dataDate")
    return {
        **inspection, "snapshotKey": snapshot_id or snapshot_key(snapshot),
        "conditions": validation["conditions"], "sources": sources,
        "rows": rows, "counts": counts,
    }


def diff_screens(previous, current):
    """Attribute changes to rules only if both evaluations used the same data."""
    empty = {"baseline": False, "changed": 0, "added": [], "removed": [], "changes": []}
    if not previous or not previous.get("ok") or not current or not current.get("ok"):
        return empty
    if previous["snapshotKey"] != current["snapshotKey"]:
        return {**empty, "reason": "snapshot-changed"}

    prior = {row["symbol"]: row["status"] for row in previous["rows"]}
    changes = []
    for row in current["rows"]:
        former_status = prior.get(row["symbol"])
        if former_status and former_status != row["status"]:
            changes.append({
                "symbol": row["symbol"], "name": row["name"],
                "from": former_status, "to": row["status"],
            })
    return {
        "baseline": True, "changed": len(changes),
        "added": [change for change in changes if change["to"] == "matched"],
        "removed": [change for change in changes if change["from"] == "matched"],
        "changes": changes,
    }
