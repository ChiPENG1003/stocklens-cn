"""Exercise native HTTP and browser transport with the real core and snapshot."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stocklens.server import create_application
from stocklens.workbench import DEFAULT_CONDITIONS, Workbench, browser_invoke, browser_load

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_TEXT = (ROOT / "data" / "snapshot.json").read_text(encoding="utf-8")
SNAPSHOT = json.loads(SNAPSHOT_TEXT)


def invoke(application, operation, payload=None):
    body = json.dumps({"method": operation, "payload": payload}).encode()
    environ = {
        "PATH_INFO": "/api/workbench", "REQUEST_METHOD": "POST",
        "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body),
    }
    statuses = []
    data = b"".join(application(environ, lambda status, headers: statuses.append(status)))
    return int(statuses[0].split()[0]), json.loads(data)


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
