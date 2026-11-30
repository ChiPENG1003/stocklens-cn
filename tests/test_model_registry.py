from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from stocklens.llm import ProviderError
from stocklens.model_registry import ModelRegistry, _Model


class StubClient:
    def __init__(self, run=None):
        self.calls = 0
        self.run = run or (lambda: True)

    def check_access(self):
        self.calls += 1
        return self.run()


def show_failure(reason=None):
    error = ProviderError("Details from the upstream service")
    if reason is not None:
        error.reason = reason
    raise error


class ModelRegistryTests(unittest.TestCase):
    def test_settings_take_per_key_precedence_without_loading_process_environment(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {
            "OPENAI_API_KEY": "",
            "STOCKLENS_LLM_PROVIDER": "deepseek",
            "STOCKLENS_DEEPSEEK_MODEL": "deepseek-v4-pro",
        }, clear=True):
            dotenv_path = Path(directory) / ".env.local"
            dotenv_path.write_text(
                'OPENAI_API_KEY="\n'
                'ANTHROPIC_API_KEY=\n'
                'STOCKLENS_LLM_PROVIDER=claude\n'
                'STOCKLENS_DEEPSEEK_MODEL=deepseek-flash\n'
                'STOCKLENS_CLAUDE_MODEL="claude-sonnet-5-5" # direct model selection\n'
                'ARK_API_KEY=""\n',
                encoding="utf-8",
            )
            registry = ModelRegistry.from_environment(dotenv_path=dotenv_path)
            self.assertEqual(registry.default_id, "deepseek:deepseek-v4-pro")
            self.assertNotIn("STOCKLENS_CLAUDE_MODEL", os.environ)
            models = registry.list_models()
            self.assertEqual({row["provider"] for row in models}, {"openai", "claude", "deepseek", "doubao"})
            self.assertEqual({row["status"] for row in models}, {"unconfigured"})
            self.assertFalse(registry.llm_available)

    def test_local_files_merge_in_priority_order_and_blank_values_fall_through(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"ARK_API_KEY": ""}, clear=True):
            local = Path(directory) / ".env.local"
            shared = Path(directory) / ".env"
            local.write_text(
                "OPENAI_API_KEY=\n"
                "STOCKLENS_DEEPSEEK_MODEL=deepseek-v4-pro\n",
                encoding="utf-8",
            )
            shared.write_text(
                "OPENAI_API_KEY=sk-from-dotenv\n"
                "STOCKLENS_LLM_PROVIDER=deepseek\n"
                "STOCKLENS_DEEPSEEK_MODEL=deepseek-flash\n"
                "ARK_API_KEY=ark-hidden-by-process\n",
                encoding="utf-8",
            )
            registry = ModelRegistry.from_environment(dotenv_path=(local, shared))
            status = {row["id"]: row["status"] for row in registry.list_models()}
            # .env supplies settings that .env.local leaves out.
            self.assertEqual(registry.default_id, "deepseek:deepseek-v4-pro")
            # .env.local wins over .env for the same setting (deepseek-v4-pro, not deepseek-flash).
            # A blank OPENAI_API_KEY in .env.local does not hide the key in .env.
            self.assertEqual(status["openai:gpt-4.1-mini"], "unchecked")
            # A process value, even blank, overrides both files.
            self.assertTrue(all(value == "unconfigured" for key, value in status.items() if key.startswith("doubao:")))
            self.assertNotIn("OPENAI_API_KEY", os.environ)

    def test_missing_local_files_are_ignored(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            paths = (Path(directory) / ".env.local", Path(directory) / ".env")
            registry = ModelRegistry.from_environment(dotenv_path=paths)
            self.assertFalse(registry.llm_available)

    def test_malformed_dotenv_error_names_the_file(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            shared = Path(directory) / ".env"
            shared.write_text('OPENAI_API_KEY="\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"^\.env 第 1 行"):
                ModelRegistry.from_environment(dotenv_path=(Path(directory) / ".env.local", shared))

    def test_legacy_model_override_is_allowed_only_by_explicit_server_configuration(self):
        with patch.dict(os.environ, {"STOCKLENS_LLM_MODEL": "gpt-4.1"}, clear=True):
            registry = ModelRegistry.from_environment()
        self.assertEqual(registry.default_id, "openai:gpt-4.1")
        self.assertIsNone(registry.get_provider())
        self.assertIsNone(registry.get_provider("openai:gpt-4.1-undeclared"))
        self.assertIsNone(registry.check_model("openai:gpt-4.1-undeclared"))
        self.assertEqual(registry.check_model(registry.default_id)["status"], "unconfigured")

    def test_bad_config_has_a_safe_message_without_echoing_values(self):
        with patch.dict(os.environ, {"STOCKLENS_LLM_PROVIDER": "unknown"}, clear=True):
            with self.assertRaisesRegex(ValueError, r"STOCKLENS_LLM_PROVIDER"):
                ModelRegistry.from_environment()
        with patch.dict(os.environ, {"STOCKLENS_DOUBAO_MODEL": "wrong-model"}, clear=True):
            with self.assertRaisesRegex(ValueError, r"STOCKLENS_DOUBAO_MODEL"):
                ModelRegistry.from_environment()

    def test_check_result_is_cached_and_only_public_diagnostics_are_returned(self):
        selected = _Model("openai", "gpt-4.1-mini", "GPT-4.1 mini")
        client = StubClient(lambda: show_failure("authentication"))
        elapsed = [0]
        registry = ModelRegistry([selected], {selected.id: client}, selected.id, clock=lambda: elapsed[0])
        self.assertTrue(registry.llm_available)
        self.assertIs(registry.get_provider(), client)
        self.assertEqual(registry.list_models()[0]["status"], "unchecked")
        result = registry.check_model(selected.id)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["reason"], "authentication")
        self.assertNotIn("Details", repr(result))
        self.assertEqual(registry.check_model(selected.id), result)
        self.assertEqual(client.calls, 1)
        elapsed[0] = 31
        client.run = lambda: True
        repaired = registry.check_model(selected.id)
        self.assertEqual(repaired["status"], "available")
        self.assertNotIn("reason", repaired)
        self.assertEqual(client.calls, 2)
        self.assertEqual(registry.check_model(selected.id), repaired)
        self.assertEqual(client.calls, 2)

    def test_duplicate_checks_for_same_model_share_one_network_call(self):
        model = _Model("deepseek", "deepseek-flash", "DeepSeek Flash")
        entered, release = Event(), Event()

        def access():
            entered.set()
            return release.wait(3)

        client = StubClient(access)
        registry = ModelRegistry([model], {model.id: client}, model.id)
        with ThreadPoolExecutor(max_workers=2) as executor:
            initial = executor.submit(registry.check_model, model.id)
            try:
                self.assertTrue(entered.wait(3))
                other = executor.submit(registry.check_model, model.id)
            finally:
                release.set()
            self.assertEqual(initial.result(3), other.result(3))
            self.assertEqual(other.result(3)["status"], "available")
        self.assertEqual(client.calls, 1)

    def test_alternatives_probe_one_per_provider_and_reuse_verified_rows(self):
        selected = _Model("openai", "gpt-4.1-mini", "GPT-4.1 mini")
        choices = [
            _Model("openai", "gpt-6-luna", "GPT-6 Luna"),
            _Model("claude", "claude-haiku-5-5", "Claude Haiku"),
            _Model("deepseek", "deepseek-flash", "DeepSeek Flash"),
            _Model("doubao", "doubao-seed-2-1-lite-260915", "豆包 Lite"),
        ]
        extra = [
            _Model("openai", "gpt-6.2-sol", "GPT-6.2 Sol"),
            _Model("deepseek", "deepseek-v4-pro", "DeepSeek V4 Pro"),
        ]
        barrier = Barrier(len(choices))

        def access():
            barrier.wait(3)
            return True

        clients = {selected.id: StubClient(lambda: show_failure("permission"))}
        clients.update({model.id: StubClient(access) for model in choices})
        clients.update({model.id: StubClient() for model in extra})
        registry = ModelRegistry([selected, *choices, *extra], clients, selected.id)
        self.assertEqual(registry.check_model(selected.id)["status"], "unavailable")
        rows = registry.check_alternatives(selected.id)
        self.assertEqual(
            {row["id"] for row in rows if row["status"] == "available"},
            {item.id for item in choices},
        )
        self.assertEqual(registry.check_alternatives(selected.id), rows)
        self.assertTrue(all(clients[model.id].calls == 1 for model in choices))
        self.assertTrue(all(clients[model.id].calls == 0 for model in extra))

    def test_authentication_failure_skips_alternatives_sharing_the_same_key(self):
        selected = _Model("openai", "gpt-4.1-mini", "GPT-4.1 mini")
        same_key = _Model("openai", "gpt-5.4-mini", "GPT-5.4 mini")
        other_provider = _Model("claude", "claude-haiku-5-5", "Claude Haiku")
        clients = {
            selected.id: StubClient(lambda: show_failure("authentication")),
            same_key.id: StubClient(),
            other_provider.id: StubClient(),
        }
        registry = ModelRegistry([selected, same_key, other_provider], clients, selected.id)
        self.assertEqual(registry.check_model(same_key.id)["status"], "available")
        registry.check_model(selected.id)
        rows = {row["id"]: row for row in registry.check_alternatives(selected.id)}
        self.assertEqual(rows[same_key.id]["status"], "unavailable")
        self.assertEqual(rows[same_key.id]["reason"], "authentication")
        self.assertEqual(rows[other_provider.id]["status"], "available")
        self.assertEqual(clients[same_key.id].calls, 1)

    def test_alternatives_refresh_expired_checks_without_hiding_last_known_status(self):
        selected = _Model("openai", "gpt-4.1-mini", "GPT-4.1 mini")
        other = _Model("deepseek", "deepseek-flash", "DeepSeek Flash")
        elapsed = [0]
        client = StubClient(lambda: show_failure("timeout"))
        registry = ModelRegistry([selected, other], {other.id: client}, selected.id, clock=lambda: elapsed[0])
        rows = registry.check_alternatives(selected.id)
        self.assertEqual(rows[1]["reason"], "timeout")
        self.assertEqual(registry.check_alternatives(selected.id), rows)
        self.assertEqual(client.calls, 1)
        elapsed[0] = 31
        client.run = lambda: True
        self.assertEqual(registry.list_models(), rows)
        self.assertEqual(registry.check_alternatives(selected.id)[1]["status"], "available")
        self.assertEqual(client.calls, 2)
        elapsed[0] = 332
        self.assertEqual(registry.list_models()[1]["status"], "available")
        self.assertEqual(registry.check_alternatives(selected.id)[1]["status"], "available")
        self.assertEqual(client.calls, 3)

    def test_fresh_alternative_authentication_failure_blocks_shared_credentials(self):
        selected = _Model("openai", "gpt-4.1-mini", "GPT-4.1 mini")
        first = _Model("deepseek", "deepseek-flash", "DeepSeek Flash")
        second = _Model("deepseek", "deepseek-v4-pro", "DeepSeek V4 Pro")
        clients = {first.id: StubClient(lambda: show_failure("authentication")), second.id: StubClient()}
        elapsed = [0]
        registry = ModelRegistry([selected, first, second], clients, selected.id, clock=lambda: elapsed[0])
        self.assertEqual(registry.check_alternatives(selected.id)[1]["reason"], "authentication")
        self.assertEqual(registry.check_alternatives(selected.id)[2]["status"], "unchecked")
        self.assertEqual(clients[second.id].calls, 0)
        elapsed[0] = 31
        clients[first.id].run = lambda: True
        self.assertEqual(registry.check_alternatives(selected.id)[1]["status"], "available")
