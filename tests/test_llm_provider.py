from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from stocklens.llm import (
    DEFAULT_MODEL, DEFAULT_TIMEOUT, MAX_REQUEST_BYTES, MAX_RESPONSE_BYTES,
    RESPONSES_URL, OpenAIClient, ProviderError,
)


QUOTE = "希望价格近２０日更平稳"
CLAUSES = [{"id": "clause-1", "quote": QUOTE}]
ANNOTATION = {
    "clauseId": "clause-1",
    "quote": QUOTE,
    "dimension": "price_variability",
    "direction": "lower",
    "windowDays": 20,
}
FACTS = [{"id": "fact-1", "text": "此条件无法判定，因为相关字段缺失。"}]


def envelope(value=None, *, status="completed", content=None):
    if content is None:
        content = [{"type": "output_text", "text": json.dumps(value, ensure_ascii=False)}]
    data = {
        "status": status,
        "output": [
            {"type": "reasoning", "id": "reasoning-1"},
            {"type": "message", "role": "assistant", "content": content},
        ],
    }
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


class OpenAIProviderTests(unittest.TestCase):
    def client_for(self, raw):
        opener = Mock(return_value=BytesIO(raw))
        return OpenAIClient("", opener=opener), opener

    def test_missing_and_empty_configuration_leave_the_llm_disabled(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            path = Path(folder) / ".env.local"
            self.assertIsNone(OpenAIClient.from_environment())
            self.assertIsNone(OpenAIClient.from_environment(dotenv_path=path))
            path.write_text('# Local settings\nOPENAI_API_KEY="" # unset\n', encoding="utf-8")
            self.assertIsNone(OpenAIClient.from_environment(dotenv_path=path))
            self.assertNotIn("OPENAI_API_KEY", os.environ)

    def test_env_override_skips_reading_local_config(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}, clear=True):
            with patch("stocklens.llm._read_local_api_key") as local:
                self.assertIsNone(OpenAIClient.from_environment(dotenv_path=Path(".env.local")))
            local.assert_not_called()

    def test_malformed_local_config_has_a_path_and_line_number_in_its_error(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            path = Path(folder) / ".env.local"
            path.write_text('OPENAI_API_KEY="\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"\.env\.local 第 1 行"):
                OpenAIClient.from_environment(dotenv_path=path)

    def test_intent_sends_only_grounded_clauses_and_requests_strict_schema(self):
        client, opener = self.client_for(envelope({"annotations": [ANNOTATION]}))
        original = "已解析的部分。希望价格近20日更平稳"
        self.assertEqual(client.analyze_intent(original, CLAUSES), [ANNOTATION])
        request = opener.call_args.args[0]
        self.assertEqual(opener.call_args.kwargs["timeout"], DEFAULT_TIMEOUT)
        self.assertEqual(request.full_url, RESPONSES_URL)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer ")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        body = json.loads(request.data)
        self.assertEqual(body["model"], DEFAULT_MODEL)
        self.assertIs(body["store"], False)
        self.assertGreater(body["max_output_tokens"], 0)
        self.assertEqual(json.loads(body["input"]), {"clauses": CLAUSES})
        self.assertNotIn("已解析的部分", body["input"])
        response_format = body["text"]["format"]
        self.assertEqual(response_format["type"], "json_schema")
        self.assertIs(response_format["strict"], True)
        self.assertIs(response_format["schema"]["additionalProperties"], False)
        annotation_schema = response_format["schema"]["properties"]["annotations"]["items"]
        self.assertIs(annotation_schema["additionalProperties"], False)
        self.assertEqual(set(annotation_schema["required"]), set(ANNOTATION))

    def test_evidence_only_sends_id_and_summary_to_separate_prompt(self):
        client, opener = self.client_for(envelope({"factIds": ["fact-1"]}))
        facts = [{**FACTS[0], "unused": "不应发送"}]
        self.assertEqual(client.select_evidence("为什么无法判定？", facts), ["fact-1"])
        body = json.loads(opener.call_args.args[0].data)
        self.assertEqual(json.loads(body["input"]), {"question": "为什么无法判定？", "facts": FACTS})
        self.assertIn("Do not add facts", body["instructions"])
        self.assertEqual(body["text"]["format"]["name"], "stocklens_evidence")
        self.assertEqual(body["text"]["format"]["schema"]["required"], ["factIds"])

    def test_intent_rejects_unverified_quotes_labels_windows_and_fields(self):
        changes = [
            {"clauseId": "unknown"}, {"quote": "改过的原句"}, {"dimension": "buy"},
            {"direction": "up"}, {"windowDays": True}, {"windowDays": "20"},
            {"windowDays": 0}, {"threshold": 15},
        ]
        for change in changes:
            with self.subTest(change=change):
                client, _ = self.client_for(envelope({"annotations": [{**ANNOTATION, **change}]}))
                with self.assertRaises(ProviderError):
                    client.analyze_intent(QUOTE, CLAUSES)

    def test_evidence_rejects_new_ids_duplicates_and_free_text(self):
        invalid_results = [
            {"factIds": ["invented"]}, {"factIds": ["fact-1", "fact-1"]},
            {"factIds": ["fact-1"], "answer": "模型生成的新结论"},
        ]
        for result in invalid_results:
            with self.subTest(result=result):
                client, _ = self.client_for(envelope(result))
                with self.assertRaises(ProviderError):
                    client.select_evidence("原因？", FACTS)

    def test_invalid_input_is_never_sent(self):
        client, opener = self.client_for(b"")
        self.assertEqual(client.analyze_intent(QUOTE, []), [])
        self.assertEqual(client.select_evidence("原因？", []), [])
        with self.assertRaises(ProviderError):
            client.analyze_intent("不包含片段", CLAUSES)
        with self.assertRaises(ProviderError):
            client.select_evidence("原因？", [{"id": "fact-1", "text": "x" * MAX_REQUEST_BYTES}])
        opener.assert_not_called()

    def test_refusals_incomplete_output_and_large_or_malformed_payloads(self):
        responses = [
            envelope(content=[{"type": "refusal", "refusal": "request details"}]),
            envelope({"factIds": []}, status="incomplete"),
            envelope(content=[{"type": "output_text", "text": "invalid JSON"}]),
            b"x" * (MAX_RESPONSE_BYTES + 1),
        ]
        for raw in responses:
            with self.subTest(raw_size=len(raw)):
                client, _ = self.client_for(raw)
                with self.assertRaises(ProviderError) as raised:
                    client.select_evidence("原因？", FACTS)
                self.assertNotIn("request details", str(raised.exception))

    def test_http_and_network_failures_do_not_surface_upstream_details(self):
        errors = [
            HTTPError(RESPONSES_URL, 401, "private", {}, BytesIO(b"private API response")),
            URLError("private information"),
            TimeoutError("private information"),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                client = OpenAIClient("", opener=Mock(side_effect=error))
                with self.assertRaises(ProviderError) as raised:
                    client.select_evidence("原因？", FACTS)
                self.assertNotIn("private", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
