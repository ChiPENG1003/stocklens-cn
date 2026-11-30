"""Exercise native HTTP and browser transport with the real core and snapshot."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stocklens.llm import ProviderError
from stocklens.server import create_application
from stocklens.workbench import DEFAULT_CONDITIONS, Workbench, browser_invoke, browser_load

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_TEXT = (ROOT / "data" / "snapshot.json").read_text(encoding="utf-8")
SNAPSHOT = json.loads(SNAPSHOT_TEXT)


def invoke(application, operation, payload=None, *, origin=None):
    body = json.dumps({"method": operation, "payload": payload}).encode()
    environ = {
        "PATH_INFO": "/api/workbench", "REQUEST_METHOD": "POST",
        "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body),
    }
    if origin:
        environ["HTTP_ORIGIN"] = origin
    statuses = []
    data = b"".join(application(environ, lambda status, headers: statuses.append(status)))
    return int(statuses[0].split()[0]), json.loads(data)


class RecordingProvider:
    def __init__(self):
        self.intents = []
        self.evidence = []
        self.fail = False

    def analyze_intent(self, text, clauses):
        self.intents.append(clauses)
        if self.fail:
            raise ProviderError("provider unavailable in test")
        return [{
            "clauseId": clause["id"], "quote": clause["quote"], "dimension": "price_variability",
            "direction": "lower", "windowDays": None,
        } for clause in clauses]

    def select_evidence(self, question, facts):
        self.evidence.append((question, facts))
        if self.fail:
            raise ProviderError("provider unavailable in test")
        return [facts[0]["id"]]


class RegistryFixture:
    first = "openai:gpt"
    second = "anthropic:claude"
    missing = "deepseek:flash"

    def __init__(self):
        self.providers = {self.first: RecordingProvider(), self.second: RecordingProvider()}
        self.status = {self.first: "unchecked", self.second: "unchecked", self.missing: "unconfigured"}
        self.default_id = self.first
        self.llm_available = True
        self.checked = []

    def list_models(self):
        return [{"id": model_id, "status": status} for model_id, status in self.status.items()]

    def get_provider(self, model_id):
        return self.providers.get(model_id)

    def check_model(self, model_id):
        if model_id not in self.status:
            return None
        self.checked.append(model_id)
        if model_id in self.providers:
            self.status[model_id] = "available"
        return {"id": model_id, "status": self.status[model_id]}

    def check_alternatives(self, model_id):
        for row in self.list_models():
            if row["id"] != model_id and row["status"] == "unchecked":
                self.check_model(row["id"])


class RuntimeTests(unittest.TestCase):
    def test_browser_entrypoint_uses_python_with_no_executable_interpolation(self):
        browser_load(SNAPSHOT_TEXT)
        text = '经营改善、估值合理、走势相对稳定'
        reply = json.loads(browser_invoke("parseIntent", json.dumps({"text": text})))
        self.assertTrue(reply["ok"])
        self.assertEqual(len(reply["data"]["clarifications"]), 3)
        invalid = json.loads(browser_invoke("unknown", "{}"))
        self.assertFalse(invalid["ok"])

    def test_native_api_matches_default_and_runs_same_snapshot_impact(self):
        app = create_application()
        status, bootstrap = invoke(app, "initialize")
        self.assertEqual(status, 200)
        boot = bootstrap["data"]
        self.assertEqual(boot["snapshot"]["stockCount"], 12)
        self.assertEqual(boot["snapshot"]["asOf"], SNAPSHOT["asOf"])
        self.assertEqual(boot["snapshot"]["scope"], SNAPSHOT["scope"])
        self.assertEqual(boot["defaultResult"]["counts"]["matched"], 3)
        changed = deepcopy(DEFAULT_CONDITIONS)
        changed[-1]["threshold"] = 40
        status, reply = invoke(app, "runScreen", {
            "conditions": changed,
            "previousConditions": DEFAULT_CONDITIONS,
            "expectedSnapshotId": boot["snapshot"]["id"],
        })
        self.assertEqual(status, 200)
        self.assertEqual(reply["data"]["result"]["counts"]["matched"], 4)
        self.assertEqual([stock["name"] for stock in reply["data"]["impact"]["added"]], ["恒瑞医药"])
        result = reply["data"]["result"]
        self.assertEqual(len(result["snapshotKey"]), 64)
        self.assertNotIn("metrics", result["rows"][0])
        self.assertTrue(result["sources"])
        status, reply = invoke(app, "runScreen", {
            "conditions": changed,
            "previousConditions": DEFAULT_CONDITIONS,
            "expectedSnapshotId": "other-version",
        })
        self.assertEqual(status, 200)
        self.assertIsNone(reply["data"]["impact"])

    def test_native_api_flags_corrupt_data_and_can_recover(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data_file = root / "data" / "snapshot.json"
            data_file.parent.mkdir()
            app = create_application(root)
            self.assertEqual(invoke(app, "initialize")[0], 503)
            data_file.write_text(SNAPSHOT_TEXT, encoding="utf-8")
            self.assertEqual(invoke(app, "initialize")[0], 200)
            data_file.write_text("bad json", encoding="utf-8")
            self.assertEqual(invoke(app, "checkMonitor", {"conditions": DEFAULT_CONDITIONS})[0], 503)
            self.assertEqual(invoke(app, "runScreen", {"conditions": DEFAULT_CONDITIONS})[0], 503)
            self.assertEqual(invoke(app, "refresh")[0], 503)
            data_file.write_text(SNAPSHOT_TEXT, encoding="utf-8")
            self.assertEqual(invoke(app, "refresh")[0], 200)

    def test_authorized_snapshot_path_uses_same_validation(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            alternate = root / "replacement.json"
            app = create_application(root, snapshot_file=alternate)
            self.assertEqual(invoke(app, "initialize")[0], 503)
            replacement = deepcopy(SNAPSHOT)
            replacement["name"] = "授权测试快照"
            alternate.write_text(json.dumps(replacement, ensure_ascii=False), encoding="utf-8")
            status, output = invoke(app, "initialize")
            self.assertEqual(status, 200)
            self.assertEqual(output["data"]["snapshot"]["name"], "授权测试快照")
            self.assertEqual(output["data"]["defaultResult"]["counts"]["matched"], 3)

    def test_native_api_validates_operation_and_shape(self):
        app = create_application()
        self.assertEqual(invoke(app, "unsupported")[0], 400)
        self.assertEqual(invoke(app, "parseIntent", {"text": 5})[0], 400)
        self.assertEqual(invoke(app, "parseIntent", ["市盈率不超过30倍"])[0], 400)
        self.assertEqual(invoke(app, "runScreen", {"conditions": None})[0], 200)
        result = invoke(app, "runScreen", {"conditions": None})[1]["data"]["result"]
        self.assertEqual(result["code"], "invalid-conditions")

    def test_llm_intent_runs_only_on_opt_in_and_keeps_explicit_rules(self):
        provider = RecordingProvider()
        app = create_application(llm_provider=provider)
        self.assertTrue(invoke(app, "initialize")[1]["data"]["llmAvailable"])
        self.assertFalse(invoke(create_application(), "capabilities")[1]["data"]["llmAvailable"])
        text = "营收同比超过 5%，股价每天走得不那么颠簸"
        local = invoke(app, "parseIntent", {"text": text})[1]["data"]
        self.assertEqual(local["intentMode"], "local")
        self.assertEqual(provider.intents, [])
        assisted = invoke(app, "parseIntent", {"text": text, "useLLM": True})[1]["data"]
        self.assertEqual(assisted["intentMode"], "llm")
        self.assertEqual(assisted["conditions"], local["conditions"])
        self.assertTrue(any(item.get("semantic") for item in assisted["clarifications"]))
        self.assertEqual([part["quote"] for part in provider.intents[0]], ["股价每天走得不那么颠簸"])

        blocked = invoke(app, "parseIntent", {"text": "帮我买入贵州茅台", "useLLM": True})[1]["data"]
        self.assertTrue(blocked["compliance"]["blocked"])
        self.assertEqual(len(provider.intents), 1)
        provider.fail = True
        fallback = invoke(app, "parseIntent", {"text": text, "useLLM": True})[1]["data"]
        self.assertEqual(fallback.pop("intentMode"), "fallback")
        local.pop("intentMode")
        self.assertEqual(fallback, local)

    def test_llm_evidence_is_recomputed_and_tied_to_the_displayed_snapshot(self):
        provider = RecordingProvider()
        app = create_application(llm_provider=provider)
        snapshot_id = invoke(app, "initialize")[1]["data"]["snapshot"]["id"]
        query = {
            "question": "恒瑞医药为何被排除？", "conditions": DEFAULT_CONDITIONS,
            "snapshotId": snapshot_id, "stockId": "600276.SH",
        }
        result = invoke(app, "explainEvidence", query)[1]["data"]
        self.assertEqual(result["mode"], "llm")
        self.assertIn("排除", result["explanation"])
        self.assertIn("36.51349629", result["facts"][0]["text"])
        self.assertEqual(result["facts"][0]["id"], provider.evidence[0][1][0]["id"])

        stale = {**query, "snapshotId": "older-snapshot"}
        self.assertGreaterEqual(invoke(app, "explainEvidence", stale)[0], 400)
        self.assertEqual(len(provider.evidence), 1)
        provider.fail = True
        self.assertEqual(invoke(app, "explainEvidence", query)[1]["data"]["mode"], "fallback")

    def test_llm_impact_evidence_uses_a_verified_rule_change(self):
        provider = RecordingProvider()
        app = create_application(llm_provider=provider)
        snapshot_id = invoke(app, "initialize")[1]["data"]["snapshot"]["id"]
        changed = deepcopy(DEFAULT_CONDITIONS)
        changed[-1]["threshold"] = 40
        status, reply = invoke(app, "explainEvidence", {
            "question": "两次筛选的名单有什么变化？", "conditions": changed,
            "previousConditions": DEFAULT_CONDITIONS, "snapshotId": snapshot_id,
        })
        self.assertEqual(status, 200)
        self.assertIn("新增 1 只", reply["data"]["explanation"])
        self.assertIn("≤ 40 倍", reply["data"]["facts"][0]["text"])
        self.assertIn("恒瑞医药", provider.evidence[0][1][1]["text"])

    def test_pages_origin_can_use_only_the_configured_ai_routes(self):
        origin = "https://chipeng1003.github.io"
        app = create_application(llm_provider=RecordingProvider(), llm_allowed_origin=origin)
        self.assertEqual(invoke(app, "capabilities", origin=origin)[0], 200)
        self.assertEqual(invoke(app, "initialize", origin=origin)[0], 403)
        self.assertEqual(invoke(app, "capabilities", origin="https://unrelated.example")[0], 403)

        response = []
        body = app({
            "PATH_INFO": "/api/workbench", "REQUEST_METHOD": "OPTIONS", "HTTP_ORIGIN": origin,
            "HTTP_ACCESS_CONTROL_REQUEST_METHOD": "POST",
        }, lambda status, headers: response.append((status, dict(headers))))
        self.assertEqual(b"".join(body), b"")
        self.assertTrue(response[0][0].startswith("204"))
        self.assertEqual(response[0][1]["Access-Control-Allow-Origin"], origin)

    def test_model_selection_routes_only_verified_ids_into_each_ai_action(self):
        registry = RegistryFixture()
        app = create_application(model_registry=registry)
        bootstrap = invoke(app, "initialize")[1]["data"]
        self.assertEqual(bootstrap["llmModels"], registry.list_models())
        self.assertEqual(bootstrap["defaultModelId"], registry.first)
        self.assertEqual(registry.checked, [])

        request = {"text": "股价每天走得不那么颠簸", "useLLM": True, "modelId": registry.second}
        self.assertEqual(invoke(app, "parseIntent", request)[1]["data"]["intentMode"], "fallback")
        selected = invoke(app, "checkModel", {"modelId": registry.second})[1]["data"]
        self.assertEqual(selected["selected"]["status"], "available")
        self.assertEqual(invoke(app, "parseIntent", request)[1]["data"]["intentMode"], "llm")
        self.assertEqual(len(registry.providers[registry.second].intents), 1)
        self.assertFalse(registry.providers[registry.first].intents)

        evidence = {
            "question": "恒瑞医药为何被排除？", "conditions": DEFAULT_CONDITIONS,
            "snapshotId": bootstrap["snapshot"]["id"], "stockId": "600276.SH", "modelId": registry.second,
        }
        self.assertEqual(invoke(app, "explainEvidence", evidence)[1]["data"]["mode"], "llm")
        self.assertEqual(len(registry.providers[registry.second].evidence), 1)
        self.assertFalse(registry.providers[registry.first].evidence)

    def test_unconfigured_model_can_show_verified_alternatives_from_the_pages_backend(self):
        registry = RegistryFixture()
        origin = "https://chipeng1003.github.io"
        app = create_application(model_registry=registry, llm_allowed_origin=origin)
        response = invoke(app, "capabilities", origin=origin)[1]["data"]
        self.assertTrue(response["llmAvailable"])
        self.assertEqual(registry.checked, [])
        self.assertEqual(invoke(app, "checkModel", {"modelId": "arbitrary-id"}, origin=origin)[0], 400)
        self.assertEqual(invoke(app, "checkModel", {"modelId": registry.missing}, origin="https://unrelated.example")[0], 403)
        self.assertEqual(registry.checked, [])

        status, reply = invoke(app, "checkModel", {"modelId": registry.missing}, origin=origin)
        self.assertEqual(status, 200)
        self.assertEqual(reply["data"]["selected"]["status"], "unconfigured")
        self.assertEqual([row["id"] for row in reply["data"]["llmModels"] if row["status"] == "available"],
                         [registry.first, registry.second])

    def test_untraceable_malformed_source_ids_remain_visible(self):
        damaged = deepcopy(SNAPSHOT)
        damaged["stocks"][0]["metrics"]["revenueGrowth"]["sourceIds"] = [{"unexpected": True}]
        result = Workbench(damaged).dispatch("runScreen", {
            "conditions": [DEFAULT_CONDITIONS[0]],
        })["result"]
        self.assertEqual(result["rows"][0]["status"], "unknown")
        self.assertEqual(result["rows"][0]["rules"][0]["reasonCode"], "untraceable")


if __name__ == "__main__":
    unittest.main()
