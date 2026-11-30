"""Server-side model configuration and availability checks."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
import re
from threading import BoundedSemaphore, Condition
from time import monotonic

from .llm import (
    ClaudeClient,
    DeepSeekClient,
    DoubaoClient,
    OpenAIClient,
    ProviderError,
    _read_local_settings,
)


@dataclass(frozen=True)
class _Provider:
    name: str
    api_key_setting: str
    model_setting: str
    client: type
    model_prefixes: tuple[str, ...]
    models: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class _Model:
    provider: str
    model: str
    label: str

    @property
    def id(self):
        return f"{self.provider}:{self.model}"


_PROVIDERS = {
    "openai": _Provider(
        "OpenAI", "OPENAI_API_KEY", "STOCKLENS_OPENAI_MODEL", OpenAIClient,
        ("gpt-", "chatgpt-", "o1", "o3", "o4", "codex-", "ft:"),
        (("gpt-4.1-mini", "GPT-4.1 mini"), ("gpt-5.4-mini", "GPT-5.4 mini"),
         ("gpt-6-luna", "GPT-6 Luna"),
         ("gpt-6.2-sol", "GPT-6.2 Sol"), ("gpt-6.2-astra", "GPT-6.2 Astra")),
    ),
    "claude": _Provider(
        "Anthropic", "ANTHROPIC_API_KEY", "STOCKLENS_CLAUDE_MODEL", ClaudeClient,
        ("claude-",),
        (("claude-haiku-5-5", "Claude Haiku 5.5"), ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
         ("claude-opus-5-5", "Claude Opus 5.5")),
    ),
    "deepseek": _Provider(
        "DeepSeek", "DEEPSEEK_API_KEY", "STOCKLENS_DEEPSEEK_MODEL", DeepSeekClient,
        ("deepseek-",),
        (("deepseek-flash", "DeepSeek Flash"), ("deepseek-v4-pro", "DeepSeek V4 Pro")),
    ),
    "doubao": _Provider(
        "火山方舟", "ARK_API_KEY", "STOCKLENS_DOUBAO_MODEL", DoubaoClient,
        ("doubao-", "ep-"),
        (("doubao-seed-2-1-lite-260915", "豆包 Seed 2.1 Lite"),
         ("doubao-seed-2-1-pro-260915", "豆包 Seed 2.1 Pro")),
    ),
}
_PROVIDER_ALIASES = {"anthropic": "claude", "ark": "doubao"}
_PROVIDER_SETTING = "STOCKLENS_LLM_PROVIDER"
_MODEL_SETTING = "STOCKLENS_LLM_MODEL"
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")
_CHECK_CONCURRENCY = 4
_AVAILABLE_TTL = 300
_UNAVAILABLE_TTL = 30
_FAILURE_REASONS = {
    "authentication", "permission", "model", "rate_limit", "upstream", "network", "timeout",
    "invalid_response", "refusal", "incomplete", "request",
}


def _configured_override(value, setting, provider):
    if value and (not _MODEL_ID.fullmatch(value) or not value.startswith(provider.model_prefixes)):
        raise ValueError(f"{setting} 需要该供应商的有效模型 ID。")
    return value


class ModelRegistry:
    """Keep server-allowed models and credential checks separate from stock requests."""

    def __init__(self, models, clients, default_id, *, clock=monotonic):
        self._models = {model.id: model for model in models}
        self._clients = dict(clients)
        self.default_id = default_id
        self._clock = clock
        self._condition = Condition()
        self._in_flight = set()
        self._checks = {}
        self._slots = BoundedSemaphore(_CHECK_CONCURRENCY)

    @property
    def llm_available(self):
        return bool(self._clients)

    @classmethod
    def from_environment(cls, *, dotenv_path=None):
        """Read settings from the process, then from local files in priority order.

        ``dotenv_path`` may be one file or a sequence such as ``(.env.local, .env)``.
        An earlier file wins; a blank value there does not hide a value in a later file.
        """
        names = {_PROVIDER_SETTING, _MODEL_SETTING}
        for provider in _PROVIDERS.values():
            names.update((provider.api_key_setting, provider.model_setting))
        supplied = {name: os.environ[name] for name in names if name in os.environ}
        if dotenv_path is None:
            paths = ()
        elif isinstance(dotenv_path, (str, os.PathLike)):
            paths = (dotenv_path,)
        else:
            paths = tuple(dotenv_path)
        settings = {}
        for path in reversed(paths):
            for name, value in _read_local_settings(path, names - supplied.keys()).items():
                if value or name not in settings:
                    settings[name] = value
        settings.update(supplied)

        configured = settings.get(_PROVIDER_SETTING, "").strip().lower() or "openai"
        default_provider = _PROVIDER_ALIASES.get(configured, configured)
        if default_provider not in _PROVIDERS:
            raise ValueError("STOCKLENS_LLM_PROVIDER 需要为 openai、claude、deepseek 或 doubao。")

        models, clients = [], {}
        default_id = None
        for name, provider in _PROVIDERS.items():
            overrides = []
            if name == default_provider:
                overrides.append(_configured_override(
                    settings.get(_MODEL_SETTING, "").strip(), _MODEL_SETTING, provider,
                ))
            overrides.append(_configured_override(
                settings.get(provider.model_setting, "").strip(), provider.model_setting, provider,
            ))
            labels = dict(provider.models)
            model_ids = dict.fromkeys(model for model in (*overrides, *labels) if model)
            provider_models = [
                _Model(name, model, labels.get(model, f"{provider.name} · {model}"))
                for model in model_ids
            ]
            models.extend(provider_models)
            if name == default_provider:
                default_id = provider_models[0].id

            credential = settings.get(provider.api_key_setting, "").strip()
            if credential:
                clients.update({
                    model.id: provider.client(credential, model.model) for model in provider_models
                })

        return cls(models, clients, default_id)

    def get_provider(self, model_id=None):
        model_id = self.default_id if model_id is None else model_id
        return self._clients.get(model_id) if isinstance(model_id, str) else None

    def _row(self, model):
        result = {
            "id": model.id,
            "provider": model.provider,
            "model": model.model,
            "label": model.label,
            "status": "unchecked" if model.id in self._clients else "unconfigured",
        }
        if model.id in self._checks:
            status, reason, _ = self._checks[model.id]
            result["status"] = status
            if reason:
                result["reason"] = reason
        return result

    def list_models(self):
        with self._condition:
            return [self._row(model) for model in self._models.values()]

    def check_model(self, model_id):
        model = self._models.get(model_id) if isinstance(model_id, str) else None
        if model is None:
            return None

        with self._condition:
            while model_id in self._in_flight:
                self._condition.wait()
            client = self.get_provider(model_id)
            cached = self._checks.get(model_id)
            if client is None or (cached and cached[2] > self._clock()):
                return self._row(model)
            self._in_flight.add(model_id)

        status, reason = "unavailable", "request"
        try:
            with self._slots:
                if client.check_access() is True:
                    status, reason = "available", None
                else:
                    reason = "invalid_response"
        except ProviderError as error:
            detail = getattr(error, "reason", None)
            if isinstance(detail, str) and detail in _FAILURE_REASONS:
                reason = detail
        finally:
            with self._condition:
                ttl = _AVAILABLE_TTL if status == "available" else _UNAVAILABLE_TTL
                outcome = (status, reason, self._clock() + ttl)
                if reason == "authentication":
                    for sibling_id, cached in self._checks.items():
                        if cached[0] == "available" and self._models[sibling_id].provider == model.provider:
                            self._checks[sibling_id] = outcome
                self._checks[model_id] = outcome
                self._in_flight.remove(model_id)
                self._condition.notify_all()

        with self._condition:
            return self._row(model)

    def check_alternatives(self, model_id):
        """Check one candidate per provider, excluding the already selected model."""
        with self._condition:
            now = self._clock()
            selected = self._models.get(model_id) if isinstance(model_id, str) else None
            selected_check = self._checks.get(model_id) if selected else None
            fresh = {key: check for key, check in self._checks.items() if check[2] > now}
            blocked_providers = {
                self._models[key].provider for key, check in fresh.items() if check[1] == "authentication"
            }
            if selected_check and selected_check[1] == "authentication":
                blocked_providers.add(selected.provider)
            verified_providers = {
                self._models[key].provider for key, check in fresh.items()
                if key != model_id and check[0] == "available"
            }
            candidates = {}
            for model in self._models.values():
                if (model.id != model_id and model.id in self._clients and model.id not in fresh
                        and model.provider not in blocked_providers and model.provider not in verified_providers):
                    candidates.setdefault(model.provider, model.id)

        if candidates:
            with ThreadPoolExecutor(max_workers=min(len(candidates), _CHECK_CONCURRENCY)) as executor:
                list(executor.map(self.check_model, candidates.values()))
        return self.list_models()
