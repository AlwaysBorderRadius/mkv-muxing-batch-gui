"""Lightweight UI translation helpers (English source keys, JSON catalogs)."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES = ("en", "es")

_current_language = DEFAULT_LANGUAGE
_catalog: dict[str, str] = {}
_catalog_language: str | None = None
_missing_warned: set[str] = set()
_log = logging.getLogger(__name__)


def normalize_language(language: object) -> str:
    value = str(language or "").strip().lower()
    if value in SUPPORTED_LANGUAGES:
        return value
    return DEFAULT_LANGUAGE


def _resources_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _catalog_path(language: str) -> Path:
    return _resources_root() / "Resources" / "Languages" / "ui" / f"{language}.json"


def _load_catalog(language: str) -> dict[str, str]:
    global _catalog, _catalog_language
    if language == DEFAULT_LANGUAGE:
        _catalog = {}
        _catalog_language = language
        return _catalog
    if _catalog_language == language:
        return _catalog
    _catalog_language = language
    _catalog = {}
    path = _catalog_path(language)
    try:
        with open(path, "r", encoding="utf-8") as catalog_file:
            data = json.load(catalog_file)
    except (OSError, ValueError) as error:
        _log.warning("Could not load UI catalog %s: %s", path, error)
        return _catalog
    if not isinstance(data, dict):
        _log.warning("Invalid UI catalog %s: expected a JSON object", path)
        return _catalog
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, str):
            _catalog[key] = value
    return _catalog


def set_language(language: object) -> None:
    global _current_language
    _current_language = normalize_language(language)
    _load_catalog(_current_language)


def get_language() -> str:
    return _current_language


def tr(text: str, **params: object) -> str:
    """Translate an English source string for the active interface language."""
    if not isinstance(text, str):
        return text
    catalog = _catalog
    if _current_language != DEFAULT_LANGUAGE:
        catalog = _load_catalog(_current_language)
    translated = catalog.get(text, text)
    if (
        translated == text
        and text not in catalog
        and _current_language != DEFAULT_LANGUAGE
        and text not in _missing_warned
    ):
        _missing_warned.add(text)
        _log.debug("Missing UI translation for %r (%s)", text, _current_language)
    if not params:
        return translated
    try:
        return translated.format(**params)
    except (KeyError, IndexError, ValueError):
        _log.warning("Bad placeholder formatting in UI string %r", translated)
        try:
            return text.format(**params)
        except (KeyError, IndexError, ValueError):
            return translated


def trn(singular: str, plural: str, count: int, **params: object) -> str:
    """Translate a singular/plural pair using {n} for the count."""
    template = singular if count == 1 else plural
    return tr(template, n=count, **params)


def catalog_snapshot() -> tuple[str, dict[str, str]]:
    """Return active language and a copy of its catalog (for the web viewer)."""
    catalog = _load_catalog(_current_language)
    return _current_language, dict(catalog)
