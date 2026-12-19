"""Small bounded JSON file cache for correction blocks (stdlib only)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
import time

_log = logging.getLogger(__name__)

CACHE_DIR = os.path.join(tempfile.gettempdir(), "crsubfix_correct_cache")
CACHE_TTL_DAYS = 30
CACHE_MAX_FILES = 3000


def _cleanup(directory: str, max_age_days: int, max_files: int) -> None:
    if not os.path.isdir(directory):
        return
    now = time.time()
    entries: list[tuple[float, str]] = []
    try:
        names = os.listdir(directory)
    except OSError:
        return
    for name in names:
        path = os.path.join(directory, name)
        try:
            if not os.path.isfile(path):
                continue
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if now - mtime >= max_age_days * 86400:
            try:
                os.remove(path)
            except OSError:
                _log.warning("Could not remove stale correction cache %s", path)
            continue
        entries.append((mtime, path))
    try:
        entries.sort()
        for _, path in entries[: max(0, len(entries) - max_files)]:
            try:
                os.remove(path)
            except OSError:
                _log.warning("Could not prune correction cache %s", path)
    except OSError:
        _log.warning("Could not sort correction cache", exc_info=True)


class CorrectionCache:
    def __init__(
        self,
        directory: str | None = None,
        enabled: bool = True,
        ttl_days: int = CACHE_TTL_DAYS,
        max_files: int = CACHE_MAX_FILES,
    ) -> None:
        self.directory = directory or CACHE_DIR
        self.enabled = bool(enabled)
        self.ttl_days = ttl_days
        self.max_files = max_files

    def cleanup(self) -> None:
        if self.enabled:
            _cleanup(self.directory, self.ttl_days, self.max_files)

    def _path(self, key: str) -> str:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return os.path.join(self.directory, digest + ".json")

    def get(self, key: str) -> dict | None:
        if not self.enabled:
            return None
        path = self._path(key)
        try:
            if not os.path.isfile(path):
                return None
            if (time.time() - os.path.getmtime(path)) >= self.ttl_days * 86400:
                return None
            with open(path, "r", encoding="utf-8") as cache_file:
                data = json.load(cache_file)
        except (OSError, ValueError):
            _log.warning("Ignoring unreadable correction cache %s", path, exc_info=True)
            return None
        if not isinstance(data, dict) or data.get("key") != key:
            return None
        return data.get("payload") if isinstance(data.get("payload"), dict) else None

    def put(self, key: str, payload: dict) -> None:
        if not self.enabled:
            return
        try:
            os.makedirs(self.directory, exist_ok=True)
            _cleanup(self.directory, self.ttl_days, self.max_files)
            path = self._path(key)
            tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
            with open(tmp, "w", encoding="utf-8") as cache_file:
                json.dump(
                    {"key": key, "payload": payload},
                    cache_file,
                    ensure_ascii=False,
                )
            os.replace(tmp, path)
        except OSError:
            _log.warning("Could not write correction cache", exc_info=True)
