"""OpenCode inference client for cr-subfix (stdlib only, OpenAI-compatible).

Endpoint: <base_url>/openai/v1/chat/completions
- Go subscription:      https://opencode.ai/inference/go
- Pay-as-you-go:        https://opencode.ai/inference

The API key is never stored in the repository. Resolution order:
explicit argument -> OPENCODE_API_KEY env -> CrSubfixProvider.json (AppData) ->
local OpenCode sign-in (~/.local/share/opencode/auth.json, provider opencode-go).

The model is chosen manually (UI selector / CLI --model / provider JSON): there is
no automatic model fallback. HTTP 429/5xx are retried on the same model. Switching
to the pay-as-you-go endpoint on a Go HTTP 403 is opt-in and disabled by default.
"""

from __future__ import annotations

import json
import logging
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

_log = logging.getLogger(__name__)

GO_BASE_URL = "https://opencode.ai/inference/go"
PAYGO_BASE_URL = "https://opencode.ai/inference"
DEFAULT_BASE_URL = GO_BASE_URL
DEFAULT_MODEL = "deepseek-v4.1-flash"
DEFAULT_FAVORITES = (
    "deepseek-v4.1-flash",
    "muse-ember-1.1",
    "gpt-6-luna",
    "claude-haiku-5-5",
)
MODEL_CHOICES = (
    "deepseek-v4.1-flash",
    "muse-ember-1.1",
    "gpt-6-luna",
    "claude-haiku-5-5",
    "gemini-4-argon",
    "muse-spark-1.3",
)
DEFAULT_REASONING_EFFORT = "none"
REASONING_EFFORTS = (
    "auto",
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    "max",
)
_EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
DEFAULT_MAX_TOKENS = 16384
MAX_RETRY_TOKENS = 65536
USER_AGENT = "mpv-desuka-crsubfix/1.0 (MKV Muxing Batch GUI)"
MODELS_CACHE_FILE = "CrSubfixModelsCache.json"
MODELS_CACHE_TTL_S = 600.0

# Fallback metadata when the model catalog cache is unavailable (never prices).
BUILTIN_MODEL_META: dict[str, dict] = {
    "deepseek-v4.1-flash": {
        "temperature": True,
        "reasoning": {
            "supported": True,
            "toggle": False,
            "effort": ["low", "high", "max"],
        },
    },
    "deepseek-v4.1-flash-fast": {
        "temperature": True,
        "reasoning": {
            "supported": True,
            "toggle": True,
            "effort": ["low", "high", "max"],
        },
    },
    "deepseek-v4-pro": {
        "temperature": True,
        "reasoning": {
            "supported": True,
            "toggle": False,
            "effort": ["high", "max"],
        },
    },
    "muse-ember-1.1": {
        "temperature": True,
        "reasoning": {
            "supported": True,
            "toggle": False,
            "effort": ["minimal", "low", "medium", "high", "xhigh", "max"],
        },
    },
    "muse-spark-1.3": {
        "temperature": True,
        "reasoning": {
            "supported": True,
            "toggle": False,
            "effort": ["minimal", "low", "medium", "high", "xhigh"],
        },
    },
    "gpt-6-luna": {
        "temperature": True,
        "reasoning": {
            "supported": True,
            "toggle": False,
            "effort": ["none", "low", "medium", "high", "xhigh", "max"],
        },
    },
    "gpt-5.6-luna": {
        "temperature": True,
        "reasoning": {
            "supported": True,
            "toggle": False,
            "effort": ["none", "low", "medium", "high", "xhigh", "max"],
        },
    },
    "claude-haiku-5-5": {
        "temperature": False,
        "reasoning": {
            "supported": True,
            "toggle": True,
            "effort": ["low", "medium", "high", "xhigh", "max"],
        },
    },
    "gemini-4-argon": {
        "temperature": False,
        "reasoning": {
            "supported": True,
            "toggle": False,
            "effort": ["low", "medium", "high"],
        },
    },
}

# USD per 1M tokens: (input, output, cached input read).
MODEL_PRICES: dict[str, tuple[float, float, float]] = {
    "muse-spark-1.3": (1.25, 4.25, 0.15),
    "muse-spark-1.2": (1.25, 4.25, 0.15),
    "muse-ember-1.1": (0.07, 0.35, 0.002),
    "deepseek-v4.1-flash": (0.12, 0.48, 0.0024),
    "gemini-4-argon": (4.0, 20.0, 0.20),
    "gpt-6-luna": (0.10, 0.50, 0.01),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}

try:
    import certifi

    _SSL_CONTEXT: ssl.SSLContext | None = ssl.create_default_context(cafile=certifi.where())
except Exception:  # noqa: BLE001 - fallback to the system trust store
    _SSL_CONTEXT = None


class ProviderError(RuntimeError):
    """Fatal provider failure after retries (never silent)."""


class ProviderTransportError(ProviderError):
    """Retryable network/timeout failure (never contains the API key)."""


class ProviderCancelled(RuntimeError):
    """Raised when the user cancels a running provider call."""


class ProviderHTTPError(ProviderError):
    def __init__(
        self,
        status: int,
        message: str,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = int(status)
        self.message = message
        self.retry_after = retry_after


@dataclass
class ProviderResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    finish_reason: str = ""
    attempts: int = 1
    raw_usage: dict = field(default_factory=dict)


def _appdata_dir() -> str:
    app_data = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(app_data, "MKV Muxing Batch GUI")


def provider_settings_path() -> str:
    return os.path.join(_appdata_dir(), "CrSubfixProvider.json")


_settings_lock = threading.RLock()


def _is_valid_api_key(value: str) -> bool:
    return (
        bool(value)
        and len(value) <= 300
        and all(33 <= ord(ch) <= 126 for ch in value)
    )


def _is_valid_model(value: str) -> bool:
    return (
        bool(value)
        and len(value) <= 100
        and all(33 <= ord(ch) <= 126 for ch in value)
    )


def _is_valid_base_url(value: str) -> bool:
    if len(value) > 300 or any(ord(ch) <= 32 or ord(ch) > 126 for ch in value):
        return False
    return value.lower().startswith(("http://", "https://"))


def _parse_bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        clean = value.strip().lower()
        if clean in ("1", "true", "yes", "on"):
            return True
        if clean in ("0", "false", "no", "off", ""):
            return False
    if value is None:
        return default
    _log.warning("Ignoring invalid boolean provider setting %r", value)
    return default


def _clean_favorites(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return list(DEFAULT_FAVORITES)
    favorites: list[str] = []
    for item in raw:
        value = str(item or "").strip()[:100]
        if value and _is_valid_model(value) and value not in favorites:
            favorites.append(value)
        if len(favorites) >= 100:
            break
    return favorites


def _clean_reasoning_effort(raw: object) -> str:
    value = str(raw or "").strip().lower()
    if value in ("off", "disabled", "false"):
        value = "none"
    if value in ("", "default"):
        return DEFAULT_REASONING_EFFORT
    if value in REASONING_EFFORTS:
        return value
    _log.warning("Ignoring invalid reasoning effort provider setting %r", raw)
    return DEFAULT_REASONING_EFFORT


def _sanitize_provider_settings(raw: object) -> dict:
    data = raw if isinstance(raw, dict) else {}
    raw_model = str(data.get("model") or "").strip()[:100]
    model = raw_model if _is_valid_model(raw_model) else DEFAULT_MODEL
    base_url = str(data.get("baseUrl") or "").strip().rstrip("/")[:300]
    if base_url and not _is_valid_base_url(base_url):
        _log.warning("Ignoring invalid baseUrl in cr-subfix provider settings")
        base_url = ""
    api_key = str(data.get("apiKey") or "").strip()[:300]
    if api_key and not _is_valid_api_key(api_key):
        _log.warning("Ignoring invalid saved API key characters")
        api_key = ""
    allow_paygo = _parse_bool(data.get("allowPaygoFallback", False))
    favorites = _clean_favorites(data.get("favorites"))
    reasoning_effort = _clean_reasoning_effort(
        data.get("reasoningEffort", DEFAULT_REASONING_EFFORT)
    )
    return {
        "model": model,
        "baseUrl": base_url,
        "apiKey": api_key,
        "allowPaygoFallback": allow_paygo,
        "favorites": favorites,
        "reasoningEffort": reasoning_effort,
    }


def load_provider_settings() -> dict:
    path = provider_settings_path()
    try:
        with open(path, "r", encoding="utf-8") as settings_file:
            return _sanitize_provider_settings(json.load(settings_file))
    except (OSError, ValueError):
        return _sanitize_provider_settings({})


def save_provider_settings(raw: object) -> dict:
    settings = _sanitize_provider_settings(raw)
    path = provider_settings_path()
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    with _settings_lock:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as settings_file:
                json.dump(settings, settings_file, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except OSError:
            _log.warning("Could not save cr-subfix provider settings", exc_info=True)
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                _log.warning("Could not remove provider settings temp file", exc_info=True)
    return settings


def _update_provider_settings(**changes: object) -> dict:
    with _settings_lock:
        settings = load_provider_settings()
        settings.update(changes)
        return save_provider_settings(settings)


def set_provider_model(model: str) -> dict:
    clean = str(model or "").strip()[:100]
    if clean and _is_valid_model(clean):
        return _update_provider_settings(model=clean)
    return load_provider_settings()


def set_provider_api_key(api_key: str) -> dict:
    clean = str(api_key or "").strip()[:300]
    if clean and _is_valid_api_key(clean):
        return _update_provider_settings(apiKey=clean)
    return load_provider_settings()


def clear_provider_api_key() -> dict:
    return _update_provider_settings(apiKey="")


def set_provider_paygo_fallback(enabled: bool) -> dict:
    return _update_provider_settings(allowPaygoFallback=bool(enabled))


def set_provider_reasoning_effort(effort: str) -> dict:
    clean = _clean_reasoning_effort(effort)
    return _update_provider_settings(reasoningEffort=clean)


def set_provider_favorite(model: str, favorite: bool) -> dict:
    clean = str(model or "").strip()[:100]
    if not clean or not _is_valid_model(clean):
        return load_provider_settings()
    with _settings_lock:
        settings = load_provider_settings()
        favorites = list(settings.get("favorites") or [])
        if favorite:
            if clean not in favorites:
                favorites.append(clean)
        else:
            favorites = [item for item in favorites if item != clean]
        settings["favorites"] = favorites[:100]
        return save_provider_settings(settings)


def _env_truthy(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _resolve_allow_paygo(
    settings: dict, explicit: bool | None
) -> tuple[bool, str]:
    if explicit is not None:
        return bool(explicit), "argument"
    env_value = _env_truthy("CRSUBFIX_ALLOW_PAYGO_FALLBACK")
    if env_value is not None:
        return bool(env_value), "env"
    return bool(settings.get("allowPaygoFallback", False)), "settings"


def _local_opencode_auth() -> tuple[str, str]:
    """Read the local OpenCode CLI sign-in key when present (never logged)."""
    candidates = [
        os.path.join(
            os.environ.get("USERPROFILE") or os.path.expanduser("~"),
            ".local",
            "share",
            "opencode",
            "auth.json",
        ),
        os.path.join(os.environ.get("APPDATA") or "", "opencode", "auth.json"),
    ]
    for path in candidates:
        if not path or not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as auth_file:
                data = json.load(auth_file)
        except (OSError, ValueError):
            _log.warning("Could not read local OpenCode auth file %s", path, exc_info=True)
            continue
        if not isinstance(data, dict):
            continue
        for provider in ("opencode-go", "opencode"):
            entry = data.get(provider)
            if not isinstance(entry, dict):
                continue
            key = entry.get("key") or entry.get("access")
            if isinstance(key, str) and key.strip():
                return provider, key.strip()
    return "", ""


def resolve_provider_config(
    explicit_key: str | None = None,
    explicit_base_url: str | None = None,
    explicit_model: str | None = None,
    explicit_allow_paygo: bool | None = None,
) -> dict:
    """Resolve model, base URL, key and key source without exposing the key in logs."""
    settings = load_provider_settings()
    env_key = str(os.environ.get("OPENCODE_API_KEY") or "").strip()
    auth_provider = ""
    auth_key = ""
    key = ""
    source = ""
    if explicit_key and str(explicit_key).strip():
        key, source = str(explicit_key).strip(), "argument"
    elif env_key:
        key, source = env_key, "env"
    elif settings.get("apiKey"):
        key, source = settings["apiKey"], "settings"
    else:
        auth_provider, auth_key = _local_opencode_auth()
        if auth_key:
            key, source = auth_key, f"auth:{auth_provider}"
    if key and not _is_valid_api_key(key):
        _log.warning("Ignoring API key with invalid characters from %s", source or "source")
        key, source = "", ""
    raw_model = str(explicit_model or "").strip()
    if raw_model and not _is_valid_model(raw_model):
        raw_model = ""
    model = raw_model or str(settings.get("model") or "").strip() or DEFAULT_MODEL
    if not _is_valid_model(model):
        model = DEFAULT_MODEL
    base_url = (
        str(explicit_base_url or "").strip()
        or str(os.environ.get("OPENCODE_BASE_URL") or "").strip()
        or str(settings.get("baseUrl") or "").strip()
        or DEFAULT_BASE_URL
    )
    base_url = base_url.rstrip("/")
    if not _is_valid_base_url(base_url):
        base_url = DEFAULT_BASE_URL
    allow_paygo, allow_paygo_source = _resolve_allow_paygo(
        settings, explicit_allow_paygo
    )
    env_effort = str(os.environ.get("CRSUBFIX_REASONING_EFFORT") or "").strip()
    reasoning_effort = _clean_reasoning_effort(
        env_effort or settings.get("reasoningEffort", DEFAULT_REASONING_EFFORT)
    )
    choices = list(MODEL_CHOICES)
    if model not in choices:
        choices.insert(0, model)
    return {
        "model": model,
        "models": choices,
        "baseUrl": base_url,
        "apiKey": key,
        "keySource": source,
        "hasKey": bool(key),
        "hasSavedKey": bool(settings.get("apiKey")),
        "allowPaygoFallback": allow_paygo,
        "allowPaygoSource": allow_paygo_source,
        "favorites": list(settings.get("favorites") or []),
        "reasoningEffort": reasoning_effort,
    }


def models_cache_path() -> str:
    return os.path.join(_appdata_dir(), MODELS_CACHE_FILE)


def _derive_model_catalog_urls(base_url: str) -> tuple[str, str]:
    base = str(base_url or DEFAULT_BASE_URL).rstrip("/")
    if base.endswith("/go"):
        return base + "/v1/models", base[: -len("/go")] + "/v1/models"
    return base + "/go/v1/models", base + "/v1/models"


def _fetch_models_url(url: str, timeout: float = 10.0) -> list[dict]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(
        request, timeout=timeout, context=_SSL_CONTEXT
    ) as response:
        raw_body = response.read().decode("utf-8", "replace")
    data = json.loads(raw_body)
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ProviderError("unexpected model list response")
    return items


def _model_cost(item: dict) -> tuple[float, float] | None:
    cost = item.get("cost") if isinstance(item.get("cost"), dict) else {}
    text_cost = cost.get("text") if isinstance(cost.get("text"), dict) else None
    if not text_cost:
        return None
    try:
        input_price = float((text_cost.get("input") or {}).get("price"))
        output_price = float((text_cost.get("output") or {}).get("price"))
    except (TypeError, ValueError, AttributeError):
        return None
    return input_price, output_price


def _model_meta_from_item(item: dict) -> dict:
    api = item.get("api") if isinstance(item.get("api"), dict) else {}
    protocols = sorted(
        {
            str(key or "").strip().lower()
            for key in api
            if str(key or "").strip()
        }
    )
    caps = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else {}
    raw_reasoning = (
        caps.get("reasoning") if isinstance(caps.get("reasoning"), dict) else {}
    )
    efforts: list[str] = []
    for effort in raw_reasoning.get("effort") or []:
        value = str(effort or "").strip().lower()
        if value and value not in efforts:
            efforts.append(value)
    temperature = caps.get("temperature")
    meta: dict[str, Any] = {
        "protocols": protocols,
        "reasoning": {
            "supported": bool(raw_reasoning.get("supported", False)),
            "toggle": bool(raw_reasoning.get("toggle", False)),
            "effort": efforts,
        },
    }
    if isinstance(temperature, bool):
        meta["temperature"] = temperature
    return meta


def _merge_model_meta(existing: dict, incoming: dict) -> None:
    protocols = list(existing.get("protocols") or [])
    for value in incoming.get("protocols") or []:
        if value and value not in protocols:
            protocols.append(value)
    if protocols:
        existing["protocols"] = protocols
    er = existing.get("reasoning") if isinstance(existing.get("reasoning"), dict) else {}
    ir = incoming.get("reasoning") if isinstance(incoming.get("reasoning"), dict) else {}
    if ir.get("supported") and not er.get("supported"):
        existing["reasoning"] = dict(ir)
    elif ir.get("supported") and er.get("supported"):
        merged = dict(er)
        merged["toggle"] = bool(er.get("toggle")) or bool(ir.get("toggle"))
        efforts = list(er.get("effort") or [])
        for value in ir.get("effort") or []:
            if value and value not in efforts:
                efforts.append(value)
        merged["effort"] = efforts
        existing["reasoning"] = merged
    if "temperature" in incoming:
        existing["temperature"] = bool(incoming["temperature"])


def _catalog_entry(item: object, origin: str) -> dict | None:
    if not isinstance(item, dict):
        return None
    item_type = str(item.get("type") or "chat").lower()
    if item_type and item_type != "chat":
        return None
    model_id = str(item.get("id") or "").strip()[:100]
    if not model_id or not _is_valid_model(model_id):
        return None
    name = str(item.get("name") or model_id).strip()[:120] or model_id
    cost = _model_cost(item)
    free = model_id.lower().endswith("-free") or (
        cost is not None and cost[0] == 0 and cost[1] == 0
    )
    origins = [origin]
    if free and origin == "paygo":
        origins = ["zen"]
    elif free and origin == "go":
        origins.append("zen")
    entry = {"id": model_id, "name": name, "origins": origins}
    entry.update(_model_meta_from_item(item))
    return entry


_ORIGIN_ORDER = {"go": 0, "paygo": 1, "zen": 2, "local": 3}


def _merge_catalog(
    merged: dict[str, dict], items: list[dict], origin: str
) -> None:
    for item in items:
        entry = _catalog_entry(item, origin)
        if entry is None:
            continue
        model_id = entry["id"]
        existing = merged.get(model_id)
        if existing is None:
            merged[model_id] = entry
            continue
        if existing["name"] == model_id and entry["name"] != model_id:
            existing["name"] = entry["name"]
        origins = set(existing["origins"]) | set(entry["origins"])
        existing["origins"] = sorted(
            origins, key=lambda value: _ORIGIN_ORDER.get(value, 9)
        )
        _merge_model_meta(existing, entry)


def _load_models_cache(base_url: str) -> dict | None:
    path = models_cache_path()
    try:
        with open(path, "r", encoding="utf-8") as cache_file:
            data = json.load(cache_file)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("baseUrl") != base_url:
        return None
    raw_models = data.get("models")
    if not isinstance(raw_models, list):
        return None
    models: list[dict] = []
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "").strip()[:100]
        if not model_id or not _is_valid_model(model_id):
            continue
        name = str(item.get("name") or model_id).strip()[:120] or model_id
        raw_origins = item.get("origins")
        origins = []
        if isinstance(raw_origins, list):
            for origin in raw_origins:
                value = str(origin or "").strip().lower()
                if value in _ORIGIN_ORDER and value not in origins:
                    origins.append(value)
        if not origins:
            origins = ["local"]
        entry: dict = {"id": model_id, "name": name, "origins": origins}
        raw_protocols = item.get("protocols")
        if isinstance(raw_protocols, list):
            protocols = []
            for proto in raw_protocols:
                value = str(proto or "").strip().lower()
                if value and value not in protocols:
                    protocols.append(value)
            entry["protocols"] = protocols
        raw_reasoning = item.get("reasoning")
        if isinstance(raw_reasoning, dict):
            efforts = []
            for effort in raw_reasoning.get("effort") or []:
                value = str(effort or "").strip().lower()
                if value and value not in efforts:
                    efforts.append(value)
            entry["reasoning"] = {
                "supported": bool(raw_reasoning.get("supported", False)),
                "toggle": bool(raw_reasoning.get("toggle", False)),
                "effort": efforts,
            }
        if isinstance(item.get("temperature"), bool):
            entry["temperature"] = bool(item["temperature"])
        models.append(entry)
    if not models:
        return None
    try:
        fetched_at = float(data.get("fetchedAt") or 0.0)
    except (TypeError, ValueError):
        fetched_at = 0.0
    return {
        "models": models,
        "fetched_at": fetched_at,
        "partial": data.get("partial") is True,
    }


def _save_models_cache(
    base_url: str, models: list[dict], partial: bool = False
) -> None:
    path = models_cache_path()
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    with _settings_lock:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as cache_file:
                json.dump(
                    {
                        "baseUrl": base_url,
                        "fetchedAt": time.time(),
                        "models": models,
                        "partial": bool(partial),
                    },
                    cache_file,
                    ensure_ascii=False,
                )
            os.replace(tmp, path)
        except OSError:
            _log.warning("Could not save model catalog cache", exc_info=True)
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                _log.warning("Could not remove model catalog temp file", exc_info=True)


def fallback_catalog_ids(config: dict | None = None) -> list[str]:
    config = config if isinstance(config, dict) else resolve_provider_config()
    ids: list[str] = []
    candidates = [
        str(config.get("model") or ""),
        *[str(item or "") for item in (config.get("models") or [])],
        *[str(item or "") for item in (config.get("favorites") or [])],
    ]
    for model_id in candidates:
        model_id = model_id.strip()[:100]
        if model_id and _is_valid_model(model_id) and model_id not in ids:
            ids.append(model_id)
    return ids


def _builtin_catalog(config: dict | None = None) -> list[dict]:
    return [
        {
            "id": model_id,
            "name": model_id,
            "origins": ["local"],
            **BUILTIN_MODEL_META.get(model_id, {}),
        }
        for model_id in fallback_catalog_ids(config)
    ]


def _normalize_meta(raw: object) -> dict:
    data = raw if isinstance(raw, dict) else {}
    reasoning_raw = data.get("reasoning") if isinstance(data.get("reasoning"), dict) else {}
    efforts = []
    for effort in reasoning_raw.get("effort") or []:
        value = str(effort or "").strip().lower()
        if value and value not in efforts:
            efforts.append(value)
    meta: dict[str, Any] = {
        "protocols": [str(p) for p in data.get("protocols") or []],
        "reasoning": {
            "supported": bool(reasoning_raw.get("supported", False)),
            "toggle": bool(reasoning_raw.get("toggle", False)),
            "effort": efforts,
        },
    }
    if "temperature" in data:
        meta["temperature"] = bool(data["temperature"])
    return meta


def _model_meta(model_id: str, base_url: str) -> dict:
    raw_builtin = BUILTIN_MODEL_META.get(model_id)
    meta = _normalize_meta(raw_builtin if isinstance(raw_builtin, dict) else {})
    cache = _load_models_cache(base_url)
    if cache is not None:
        for entry in cache.get("models") or []:
            if entry.get("id") == model_id:
                _merge_model_meta(meta, _normalize_meta(entry))
                break
    meta.setdefault("temperature", True)
    return meta


def get_models_catalog(force: bool = False, timeout: float = 10.0) -> dict:
    """Return chat models merged from the Go and pay-as-you-go catalogs."""
    config = resolve_provider_config()
    base_url = str(config.get("baseUrl") or DEFAULT_BASE_URL)
    favorites = list(config.get("favorites") or [])
    cache = _load_models_cache(base_url)
    now = time.time()
    if not force and cache is not None:
        age = now - float(cache.get("fetched_at") or 0.0)
        if 0 <= age < MODELS_CACHE_TTL_S:
            return {
                "models": cache["models"],
                "favorites": favorites,
                "source": "cache",
                "fetched_at": round(float(cache["fetched_at"]), 3),
                "partial": bool(cache.get("partial")),
            }
    go_url, pago_url = _derive_model_catalog_urls(base_url)
    merged: dict[str, dict] = {}
    loaded_any = False
    failed_origins: set[str] = set()
    for origin, url in (("go", go_url), ("paygo", pago_url)):
        try:
            items = _fetch_models_url(url, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - catalog endpoint fallback
            _log.warning("Could not fetch %s model catalog: %s", origin, exc)
            failed_origins.add(origin)
            continue
        loaded_any = True
        _merge_catalog(merged, items, origin)
    if loaded_any and merged:
        if failed_origins and cache is not None:
            # Keep cached models for the endpoint that just failed.
            for cached_entry in cache.get("models") or []:
                origins = list(cached_entry.get("origins") or [])
                origin_set = set(origins)
                belongs = bool(origin_set & failed_origins)
                if not belongs and "paygo" in failed_origins:
                    # Free paygo catalog models are normalized to "zen" only.
                    belongs = "zen" in origin_set and "go" not in origin_set
                if not belongs:
                    continue
                model_id = str(cached_entry.get("id") or "")
                existing = merged.get(model_id)
                if existing is None:
                    merged[model_id] = {
                        "id": model_id,
                        "name": str(cached_entry.get("name") or model_id),
                        "origins": origins,
                    }
                else:
                    merged_origins = set(existing["origins"]) | set(origins)
                    existing["origins"] = sorted(
                        merged_origins,
                        key=lambda value: _ORIGIN_ORDER.get(value, 9),
                    )
        models = sorted(
            merged.values(),
            key=lambda entry: (entry["name"].lower(), entry["id"].lower()),
        )
        _save_models_cache(base_url, models, partial=bool(failed_origins))
        return {
            "models": models,
            "favorites": favorites,
            "source": "api",
            "fetched_at": round(time.time(), 3),
            "partial": bool(failed_origins),
        }
    if cache is not None and cache.get("models"):
        return {
            "models": cache["models"],
            "favorites": favorites,
            "source": "cache",
            "fetched_at": round(float(cache.get("fetched_at") or 0.0), 3),
            "partial": True,
        }
    return {
        "models": _builtin_catalog(config),
        "favorites": favorites,
        "source": "builtin",
        "fetched_at": 0,
        "partial": True,
    }


def estimate_cost(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int = 0,
) -> float:
    prices = MODEL_PRICES.get(model)
    if not prices:
        return 0.0
    input_price, output_price, cache_price = prices
    cached = max(0, min(int(cached_tokens or 0), int(prompt_tokens or 0)))
    fresh = max(0, int(prompt_tokens or 0) - cached)
    cost = (
        fresh * input_price
        + cached * cache_price
        + max(0, int(completion_tokens or 0)) * output_price
    ) / 1_000_000.0
    return round(cost, 8)


def estimate_tokens(text: str) -> int:
    return max(1, int(len(text or "") / 3.5) + 1)


def estimate_messages_cost(model: str, messages: list[dict], output_tokens: int = 0) -> dict:
    prompt_chars = sum(len(str(m.get("content") or "")) for m in messages)
    prompt_tokens = max(1, int(prompt_chars / 3.5) + 1)
    cost = estimate_cost(model, prompt_tokens, output_tokens)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": int(output_tokens),
        "cost_usd": cost,
    }


def _sleep_interruptible(seconds: float, cancel: Callable[[], bool] | None) -> None:
    remaining = max(0.0, float(seconds))
    while remaining > 0:
        if cancel and cancel():
            raise ProviderCancelled("cancelled")
        step = min(0.25, remaining)
        time.sleep(step)
        remaining -= step


class OpenCodeProvider:
    """OpenAI-compatible chat client: one manually chosen model, retries only.

    OpenCode's gateway serves every paid/Go text model through the same Chat
    Completions endpoint (translating to native protocols when needed), so the
    model selector can use GPT/Claude/Gemini/Muse with the same OpenCode key.
    Reasoning effort and temperature are sent only when the catalog/model says
    they are supported.
    """

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        allow_paygo_fallback: bool | None = None,
        timeout: float = 150.0,
        max_retries: int = 3,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        temperature: float = 0.1,
        session_id: str | None = None,
        on_event: Callable[[str, str], None] | None = None,
        reasoning_effort: str | None = None,
    ) -> None:
        config = resolve_provider_config(
            explicit_key=api_key,
            explicit_base_url=base_url,
            explicit_model=model,
            explicit_allow_paygo=allow_paygo_fallback,
        )
        self.config = config
        self.primary_model = str(config["model"])
        self.api_key = str(config.get("apiKey") or "")
        self.key_source = str(config.get("keySource") or "")
        initial_base_url = str(config.get("baseUrl") or DEFAULT_BASE_URL).rstrip("/")
        self._initial_base_url = initial_base_url
        self._base_state = {
            "url": initial_base_url,
            "switched": False,
            "lock": threading.Lock(),
        }
        self.allow_paygo_fallback = bool(config.get("allowPaygoFallback"))
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self.max_tokens = max(0, int(max_tokens))
        self.temperature = float(temperature)
        self.reasoning_effort = _clean_reasoning_effort(
            reasoning_effort
            if reasoning_effort is not None
            else config.get("reasoningEffort", DEFAULT_REASONING_EFFORT)
        )
        self.session_id = session_id or ("ses_crsubfix_" + uuid.uuid4().hex[:16])
        self.on_event = on_event
        self._model_meta_cache: dict[str, dict] = {}

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    @property
    def base_url(self) -> str:
        return str(self._base_state["url"])

    def fork(self) -> OpenCodeProvider:
        """Return an independent client sharing config/session for parallel blocks."""
        clone = object.__new__(OpenCodeProvider)
        clone.__dict__ = dict(self.__dict__)
        clone.config = dict(self.config)
        clone._model_meta_cache = dict(self._model_meta_cache)
        return clone

    @property
    def cache_tag(self) -> str:
        return f"reasoning:{self.reasoning_effort}"

    def describe(self) -> dict:
        return {
            "model": self.primary_model,
            "models": list(self.config.get("models") or []),
            "baseUrl": self._initial_base_url,
            "hasKey": self.has_key,
            "keySource": self.key_source,
            "hasSavedKey": bool(self.config.get("hasSavedKey")),
            "allowPaygoFallback": self.allow_paygo_fallback,
            "allowPaygoSource": str(self.config.get("allowPaygoSource") or ""),
            "reasoningEffort": self.reasoning_effort,
        }

    def _meta_for(self, model: str) -> dict:
        meta = self._model_meta_cache.get(model)
        if meta is None:
            meta = _model_meta(model, self._initial_base_url)
            self._model_meta_cache[model] = meta
        return meta

    def _effective_reasoning_effort(self, model: str, meta: dict) -> str | None:
        requested = self.reasoning_effort
        if not requested or requested == "auto":
            return None
        reasoning = meta.get("reasoning") if isinstance(meta.get("reasoning"), dict) else {}
        if not reasoning.get("supported"):
            return None
        supported = [
            str(value).lower()
            for value in (reasoning.get("effort") or [])
            if str(value).strip()
        ]
        if requested == "none":
            if (
                "none" in supported
                or reasoning.get("toggle")
                or model.lower().startswith("deepseek")
            ):
                return "none"
            if supported:
                order = {name: index for index, name in enumerate(_EFFORT_ORDER)}
                return min(supported, key=lambda name: order.get(name, 99))
            return None
        if requested in supported:
            return requested
        if not supported:
            if reasoning.get("toggle"):
                return "none"
            return None
        # Pick the closest supported effort (lower is faster/cheaper).
        order = {name: index for index, name in enumerate(_EFFORT_ORDER)}
        target = order.get(requested, 2)
        supported.sort(key=lambda name: order.get(name, 99))
        best = min(
            supported,
            key=lambda name: (abs(order.get(name, 99) - target), order.get(name, 99)),
        )
        return best

    def _request_payload(
        self, model: str, messages: list[dict], max_tokens: int | None = None
    ) -> dict[str, Any]:
        meta = self._meta_for(model)
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
        }
        budget = self.max_tokens if max_tokens is None else int(max_tokens)
        if budget > 0:
            payload["max_tokens"] = budget
        if self.temperature is not None and meta.get("temperature", True):
            payload["temperature"] = self.temperature
        effort = self._effective_reasoning_effort(model, meta)
        if effort:
            payload["reasoning_effort"] = effort
        return payload

    def _event(self, kind: str, message: str) -> None:
        _log.warning("cr-subfix provider %s: %s", kind, message)
        if self.on_event:
            try:
                self.on_event(kind, message)
            except Exception:  # noqa: BLE001 - observer must not break the call
                _log.warning("cr-subfix provider event callback failed", exc_info=True)

    def _endpoint(self, base_url: str | None = None) -> str:
        base = str(base_url or self.base_url).rstrip("/")
        return base + "/openai/v1/chat/completions"

    def _request_once(
        self,
        model: str,
        messages: list[dict],
        max_tokens: int | None = None,
        base_url: str | None = None,
    ) -> ProviderResponse:
        if not self.api_key:
            raise ProviderError(
                "No OpenCode API key configured. Set OPENCODE_API_KEY, save one "
                "in the viewer, or sign in with OpenCode (provider opencode-go)."
            )
        if not _is_valid_api_key(self.api_key):
            raise ProviderError("Invalid API key characters.")
        payload = self._request_payload(model, messages, max_tokens=max_tokens)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self._endpoint(base_url),
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
                "x-opencode-session": self.session_id,
            },
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout, context=_SSL_CONTEXT
            ) as response:
                raw_body = response.read().decode("utf-8", "replace")
                status = int(getattr(response, "status", 200) or 200)
                headers = response.headers
        except urllib.error.HTTPError as exc:
            try:
                error_body = exc.read().decode("utf-8", "replace")
            except OSError:
                error_body = ""
            message = error_body[:500]
            try:
                parsed = json.loads(error_body)
                err = parsed.get("error") if isinstance(parsed, dict) else None
                if isinstance(err, dict) and err.get("message"):
                    message = str(err.get("message"))
                elif isinstance(err, str):
                    message = err
            except ValueError:
                pass
            retry_after = None
            try:
                value = exc.headers.get("Retry-After") if exc.headers else None
                if value:
                    retry_after = float(value)
            except (TypeError, ValueError, AttributeError):
                retry_after = None
            raise ProviderHTTPError(exc.code, message, retry_after) from exc
        except urllib.error.URLError as exc:
            raise ProviderTransportError(f"connection error: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ProviderTransportError(
                f"timeout after {self.timeout:.0f}s"
            ) from exc
        except OSError as exc:
            raise ProviderTransportError(f"network error: {exc}") from exc
        except ValueError:
            raise ProviderError(
                "invalid request header (check the API key characters)"
            ) from None
        if status >= 400:
            raise ProviderHTTPError(status, raw_body[:500])
        try:
            data = json.loads(raw_body)
        except ValueError as exc:
            raise ProviderError(
                f"response was not JSON (HTTP {status}); headers={dict(headers or {})}"
            ) from exc
        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            error = data.get("error") if isinstance(data, dict) else None
            raise ProviderError(f"response has no choices: {str(error or data)[:300]}")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                str(part.get("text") or "") if isinstance(part, dict) else str(part)
                for part in content
            )
        if content is None:
            content = ""
        finish_reason = str(choices[0].get("finish_reason") or "")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        cached_tokens = 0
        details = usage.get("prompt_tokens_details")
        if isinstance(details, dict):
            cached_tokens = int(details.get("cached_tokens") or 0)
        if not cached_tokens:
            cached_tokens = int(
                usage.get("prompt_cache_hit_tokens")
                or usage.get("cache_read_input_tokens")
                or 0
            )
        cost_value = None
        for candidate in (
            usage.get("cost"),
            usage.get("total_cost"),
            data.get("cost") if isinstance(data, dict) else None,
            (data.get("opencode") or {}).get("cost")
            if isinstance(data, dict) and isinstance(data.get("opencode"), dict)
            else None,
        ):
            if isinstance(candidate, (int, float)):
                cost_value = float(candidate)
                break
        if cost_value is None:
            cost_value = estimate_cost(
                model, prompt_tokens, completion_tokens, cached_tokens
            )
        return ProviderResponse(
            text=str(content or ""),
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
            cost_usd=round(float(cost_value), 8),
            finish_reason=finish_reason,
            raw_usage=dict(usage),
        )

    def chat(
        self,
        messages: list[dict],
        cancel: Callable[[], bool] | None = None,
        max_tokens: int | None = None,
    ) -> ProviderResponse:
        if not self.api_key:
            raise ProviderError(
                "No OpenCode API key configured. Set OPENCODE_API_KEY, save one "
                "in the viewer, or sign in with OpenCode."
            )
        model = self.primary_model
        attempt = 0
        paygo_attempted = False
        while attempt <= self.max_retries:
            if cancel and cancel():
                raise ProviderCancelled("cancelled")
            request_base_url = self.base_url
            try:
                response = self._request_once(
                    model,
                    messages,
                    max_tokens=max_tokens,
                    base_url=request_base_url,
                )
                if cancel and cancel():
                    raise ProviderCancelled("cancelled")
                response.attempts = attempt + 1
                return response
            except ProviderHTTPError as exc:
                code = exc.status
                if code == 401:
                    raise ProviderError(
                        "OpenCode rejected the API key (HTTP 401: invalid credential). "
                        "Check the saved key or OPENCODE_API_KEY."
                    ) from None
                if (
                    code == 403
                    and self.allow_paygo_fallback
                    and request_base_url.endswith("/go")
                    and self._initial_base_url.endswith("/go")
                    and not paygo_attempted
                ):
                    with self._base_state["lock"]:
                        self._base_state["url"] = self._initial_base_url[: -len("/go")]
                        self._base_state["switched"] = True
                    paygo_attempted = True
                    self._event(
                        "paygo",
                        "Go endpoint returned 403; retrying pay-as-you-go endpoint",
                    )
                    continue
                if code == 429:
                    if attempt >= self.max_retries:
                        raise ProviderError(
                            f"OpenCode model {model} is rate limited (HTTP 429): "
                            f"{exc.message}"
                        ) from None
                    delay = exc.retry_after
                    if delay is None:
                        delay = min(30.0, 2.0 ** attempt)
                    self._event(
                        "retry",
                        f"{model}: HTTP 429, retrying in {delay:.1f}s "
                        f"(attempt {attempt + 1}/{self.max_retries + 1})",
                    )
                    _sleep_interruptible(delay, cancel)
                    attempt += 1
                    continue
                if code >= 500:
                    if attempt >= self.max_retries:
                        raise ProviderError(
                            f"OpenCode model {model} failed (HTTP {code}): "
                            f"{exc.message}"
                        ) from None
                    delay = min(30.0, 1.5 * (2.0 ** attempt))
                    self._event(
                        "retry",
                        f"{model}: HTTP {code}, retrying in {delay:.1f}s "
                        f"(attempt {attempt + 1}/{self.max_retries + 1})",
                    )
                    _sleep_interruptible(delay, cancel)
                    attempt += 1
                    continue
                raise ProviderError(
                    f"OpenCode model {model} failed (HTTP {code}): {exc.message}"
                ) from None
            except ProviderCancelled:
                raise
            except ProviderTransportError as exc:
                message = str(exc)
                if attempt >= self.max_retries:
                    raise ProviderError(
                        f"OpenCode model {model} failed: {message}"
                    ) from None
                delay = min(30.0, 1.5 * (2.0 ** attempt))
                self._event(
                    "retry",
                    f"{model}: {message}; retrying in {delay:.1f}s "
                    f"(attempt {attempt + 1}/{self.max_retries + 1})",
                )
                _sleep_interruptible(delay, cancel)
                attempt += 1
                continue
            except ProviderError as exc:
                # Non-transport response/request errors are not retried.
                raise ProviderError(
                    f"OpenCode model {model} failed: {exc}"
                ) from None
            except Exception:  # noqa: BLE001 - never leak exception text
                # Never interpolate unexpected exception text (may contain headers).
                raise ProviderError(
                    f"OpenCode model {model} failed: unexpected error"
                ) from None
        raise ProviderError(f"OpenCode model {model} failed after retries")
