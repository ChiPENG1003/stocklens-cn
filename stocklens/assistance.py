"""Orchestrate the optional LLM calls using locally verified input and evidence."""

from collections import Counter

from .engine import diff_screens
from .intent import METRICS, OPERATORS, check_compliance, parse_intent, plan_semantic_intent
from .llm import ProviderError
from .workbench import WorkbenchError

MAX_FACTS = 24
STATUS_LABELS = {"matched": "入选", "excluded": "排除", "unknown": "无法判定"}
RULE_LABELS = {"pass": "通过", "fail": "未通过", "unknown": "无法判定"}
RULE_PRIORITY = {"fail": 0, "unknown": 1, "pass": 2}


def analyze_intent(workbench, payload, provider):
    local = workbench.dispatch("parseIntent", payload)
    local["intentMode"] = "local"
    if not isinstance(payload, dict) or payload.get("useLLM") is not True:
        return local

    text = payload["text"]
    clauses = plan_semantic_intent(text)
    if not clauses:
        return local
    local["intentMode"] = "fallback"
    if provider is None:
        return local

    try:
        hints = provider.analyze_intent(text, clauses)
    except ProviderError:
        return local

    intent = workbench.dispatch("parseIntent", payload, semantic_hints=hints)
    if any(item.get("semantic") for item in intent["clarifications"]):
        intent["intentMode"] = "llm"
        return intent
    return local


def _condition_label(condition):
    metric = METRICS[condition["metric"]]
    unit = metric["unit"] if metric.get("type") != "category" else ""
    threshold = condition["threshold"]
    return f"{metric['label']} {OPERATORS[condition['operator']]} {threshold}{(' ' + unit) if unit else ''}"


def _rule_fact(identifier, rule):
    label = _condition_label(rule["condition"])
    evidence = rule["evidence"] or {}
    status = RULE_LABELS[rule["status"]]
    if rule["status"] == "unknown":
        text = f"{label} · {status}。{rule['reason']}"
    else:
        value = evidence["value"]
        unit = evidence["unit"] if rule["condition"]["metric"] != "industry" else ""
        field = f"{value}{(' ' + unit) if unit else ''}"
        text = f"{label} · {status}。实际值 {field}，数据时点 {evidence['asOf']}。"
    return {"id": identifier, "text": text}


def _stock_facts(current, stock_id):
    stock = next((row for row in current["rows"] if row["symbol"] == stock_id), None)
    if stock is None:
        raise WorkbenchError("该股票不在当前数据快照。")

    rules = sorted(stock["rules"], key=lambda rule: RULE_PRIORITY[rule["status"]])
    facts = [_rule_fact(f"rule-{index}", rule) for index, rule in enumerate(rules[:MAX_FACTS], 1)]
    context = f"{stock['name']}（{stock['symbol']}）· {STATUS_LABELS[stock['status']]} · {current['asOf']} 快照"
    return context, facts


def _single_condition_change(previous, current):
    def triples(result):
        return Counter((item["metric"], item["operator"], item["threshold"]) for item in result["conditions"])

    before, after = triples(previous), triples(current)
    removed, added = list((before - after).elements()), list((after - before).elements())
    if len(removed) != 1 or len(added) != 1 or removed[0][:2] != added[0][:2]:
        return None
    old = dict(zip(("metric", "operator", "threshold"), removed[0]))
    new = dict(zip(("metric", "operator", "threshold"), added[0]))
    return old, new


def _impact_facts(previous, current):
    impact = diff_screens(previous, current)
    if not impact["baseline"]:
        raise WorkbenchError("请先在同一份数据上运行两次有效筛选。")

    context = (
        f"{current['asOf']} 同一快照 · 新增 {len(impact['added'])} 只 · "
        f"移出 {len(impact['removed'])} 只 · 判定变化 {impact['changed']} 只"
    )
    change = _single_condition_change(previous, current)
    facts = []
    if change:
        old, new = change
        facts.append({"id": "condition-change", "text": f"{_condition_label(old)} → {_condition_label(new)}。"})
        current_rows = {row["symbol"]: row for row in current["rows"]}

    for index, row in enumerate(impact["changes"][:MAX_FACTS - len(facts)], 1):
        prefix = f"{row['name']}（{row['symbol']}）：{STATUS_LABELS[row['from']]} → {STATUS_LABELS[row['to']]}。"
        if change:
            rule = next(rule for rule in current_rows[row["symbol"]]["rules"] if all(
                rule["condition"][key] == value for key, value in new.items()
            ))
            fact = _rule_fact(f"change-{index}", rule)
            fact["text"] = prefix + fact["text"]
        else:
            fact = {"id": f"change-{index}", "text": prefix}
        facts.append(fact)

    if not impact["changed"]:
        facts.append({"id": "no-change", "text": "两次筛选的逐股判定相同。"})
    return context, facts


def explain_evidence(workbench, payload, provider):
    if not isinstance(payload, dict):
        raise WorkbenchError("请求参数应为对象。")
    question = payload.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > 500:
        raise WorkbenchError("请提供 500 字以内的依据解读问题。")
    compliance = check_compliance(question)
    if compliance["blocked"]:
        raise WorkbenchError("请改用当前筛选结果、指标或证据提出问题。")

    stock_id = payload.get("stockId")
    if stock_id is not None and (not isinstance(stock_id, str) or not stock_id.strip()):
        raise WorkbenchError("股票标识无效。")

    with workbench.lock:
        if payload.get("snapshotId") != workbench.key:
            raise WorkbenchError("数据快照已变更，请重新运行筛选再查看解读。")
        current = workbench.screen_result(payload.get("conditions"))
        if not current["ok"]:
            raise WorkbenchError("请运行有效筛选后再查看解读。")
        if stock_id is not None:
            context, facts = _stock_facts(current, stock_id)
        else:
            previous = workbench.screen_result(payload.get("previousConditions"))
            context, facts = _impact_facts(previous, current)

    report = {"mode": "local", "explanation": context, "facts": facts[:5]}
    if provider is None:
        return report
    report["mode"] = "fallback"
    try:
        selected = provider.select_evidence(question, facts)
    except ProviderError:
        return report
    if not isinstance(selected, list) or any(not isinstance(key, str) for key in selected):
        return report
    by_id = {fact["id"]: fact for fact in facts}
    if not 1 <= len(selected) <= 5 or len(set(selected)) != len(selected) or not all(
        key in by_id for key in selected
    ):
        return report
    # Preserve a definite failure or an unknown cause, and the baseline rule in an impact comparison.
    main_fact = facts[0]
    chosen = [by_id[key] for key in selected]
    if main_fact["id"] not in selected:
        chosen = [main_fact, *chosen][:5]
    return {**report, "mode": "llm", "facts": chosen}
