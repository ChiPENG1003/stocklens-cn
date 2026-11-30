"""Transport-neutral workbench shared by CPython and the browser worker."""

from copy import deepcopy
import json
from threading import RLock

from .engine import diff_screens, inspect_snapshot, run_screen, snapshot_key
from .intent import METRICS, parse_intent, validate_conditions

DEFAULT_CONDITIONS = [
    {"id": "example-revenue", "metric": "revenueGrowth", "operator": "gte", "threshold": 5, "origin": "manual"},
    {"id": "example-pe-min", "metric": "peTtm", "operator": "gt", "threshold": 0, "origin": "manual"},
    {"id": "example-pe-max", "metric": "peTtm", "operator": "lte", "threshold": 35, "origin": "manual"},
]


class WorkbenchError(ValueError):
    """An invalid request or unusable data state that can be shown to a user."""


def compact_result(result):
    """Keep rule evidence and its sources without duplicating unused metrics."""
    if not result["ok"]:
        return result
    source_ids = set()
    rows = []
    for row in result["rows"]:
        rules = []
        for rule in row["rules"]:
            evidence = rule.get("evidence") or {}
            primary = evidence.get("source")
            if isinstance(primary, str):
                source_ids.add(primary)
            linked = evidence.get("sourceIds")
            if isinstance(linked, list):
                source_ids.update(key for key in linked if isinstance(key, str))
            cleaned = {key: value for key, value in rule.items() if key != "source"}
            rules.append(cleaned)
        rows.append({
            "symbol": row["symbol"], "name": row["name"], "industry": row.get("industry"),
            "status": row["status"], "rules": rules,
        })
    return {
        **result,
        "rows": rows,
        "sources": {key: value for key, value in result.get("sources", {}).items() if key in source_ids},
    }


class Workbench:
    def __init__(self, snapshot, as_of=None):
        self.as_of = as_of
        self.lock = RLock()
        self.replace_snapshot(snapshot)

    def replace_snapshot(self, snapshot):
        with self.lock:
            try:
                key = snapshot_key(snapshot)
            except (TypeError, ValueError) as error:
                raise WorkbenchError("数据快照包含无法序列化的字段。") from error
            state = inspect_snapshot(snapshot, as_of=self.as_of)
            if not state["ok"]:
                raise WorkbenchError(state["error"])
            if getattr(self, "key", None) == key:
                return
            self.snapshot = snapshot
            self.key = key
            self.default_result = compact_result(self.screen_result(DEFAULT_CONDITIONS))

    def snapshot_metadata(self):
        return {
            "id": self.key,
            "asOf": self.snapshot["asOf"],
            "stockCount": len(self.snapshot["stocks"]),
            **{field: self.snapshot[field] for field in (
                "mode", "name", "capturedAt", "timezone", "scope", "description", "provider",
            ) if field in self.snapshot},
        }

    def screen_result(self, conditions):
        return run_screen(self.snapshot, conditions, as_of=self.as_of, snapshot_id=self.key)

    def dispatch(self, method, payload=None, *, semantic_hints=None):
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise WorkbenchError("请求参数应为对象。")
        with self.lock:
            if method == "initialize":
                return {
                    "snapshot": self.snapshot_metadata(),
                    "metrics": METRICS,
                    "defaultConditions": deepcopy(DEFAULT_CONDITIONS),
                    "defaultResult": self.default_result,
                }
            if method == "parseIntent":
                text = payload.get("text")
                if not isinstance(text, str):
                    raise WorkbenchError("请输入中文选股意图。")
                intent = parse_intent(text, semantic_hints=semantic_hints)
                intent["validation"] = validate_conditions(intent["conditions"])
                return intent
            if method in {"runScreen", "checkMonitor"}:
                result = self.screen_result(payload.get("conditions"))
                previous = payload.get("previousConditions")
                impact = None
                if result["ok"] and previous and payload.get("expectedSnapshotId") == self.key:
                    delta = diff_screens(self.screen_result(previous), result)
                    if delta["baseline"]:
                        impact = delta
                return {"result": compact_result(result), "impact": impact}
        raise WorkbenchError("未知请求操作。")


_browser_workbench = None


def browser_load(snapshot_json):
    """Replace browser data only after parsing and inspecting a complete snapshot."""
    global _browser_workbench
    snapshot = json.loads(snapshot_json)
    if _browser_workbench is None:
        _browser_workbench = Workbench(snapshot)
    else:
        _browser_workbench.replace_snapshot(snapshot)


def browser_invoke(method, payload_json):
    if _browser_workbench is None:
        raise WorkbenchError("尚未载入数据快照。")
    try:
        reply = {"ok": True, "data": _browser_workbench.dispatch(method, json.loads(payload_json))}
    except WorkbenchError as error:
        reply = {"ok": False, "error": str(error)}
    return json.dumps(reply, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
