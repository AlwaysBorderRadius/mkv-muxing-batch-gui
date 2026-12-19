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
MODEL_CHOICES = (
    "deepseek-v4.1-flash",
    "muse-ember-1.1",
    "gpt-6-luna",
    "claude-haiku-5-5",
    "gemini-4-argon",
    "muse-spark-1.3",
)
USER_AGENT = "mpv-desuka-crsubfix/1.0 (MKV Muxing Batch GUI)"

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
    return {
        "model": model,
        "baseUrl": base_url,
        "apiKey": api_key,
        "allowPaygoFallback": allow_paygo,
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
    """OpenAI-compatible chat client: one manually chosen model, retries only."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        allow_paygo_fallback: bool | None = None,
        timeout: float = 150.0,
        max_retries: int = 3,
        max_tokens: int = 4096,
        temperature: float = 0.1,
        session_id: str | None = None,
        on_event: Callable[[str, str], None] | None = None,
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
        self.base_url = str(config.get("baseUrl") or DEFAULT_BASE_URL).rstrip("/")
        self._initial_base_url = self.base_url
        self.allow_paygo_fallback = bool(config.get("allowPaygoFallback"))
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self.max_tokens = max(0, int(max_tokens))
        self.temperature = float(temperature)
        self.session_id = session_id or ("ses_crsubfix_" + uuid.uuid4().hex[:16])
        self.on_event = on_event
        self._paygo_switched = False

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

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
        }

    def _event(self, kind: str, message: str) -> None:
        _log.warning("cr-subfix provider %s: %s", kind, message)
        if self.on_event:
            try:
                self.on_event(kind, message)
            except Exception:  # noqa: BLE001 - observer must not break the call
                _log.warning("cr-subfix provider event callback failed", exc_info=True)

    def _endpoint(self) -> str:
        return self.base_url.rstrip("/") + "/openai/v1/chat/completions"

    def _request_once(self, model: str, messages: list[dict]) -> ProviderResponse:
        if not self.api_key:
            raise ProviderError(
                "No OpenCode API key configured. Set OPENCODE_API_KEY, save one "
                "in the viewer, or sign in with OpenCode (provider opencode-go)."
            )
        if not _is_valid_api_key(self.api_key):
            raise ProviderError("Invalid API key characters.")
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "temperature": self.temperature,
        }
        if self.max_tokens > 0:
            payload["max_tokens"] = self.max_tokens
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self._endpoint(),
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
            content = message.get("reasoning_content") or ""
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
            try:
                response = self._request_once(model, messages)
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
                    and not self._paygo_switched
                    and self._initial_base_url.endswith("/go")
                    and not paygo_attempted
                ):
                    self.base_url = self._initial_base_url[: -len("/go")]
                    self._paygo_switched = True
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
