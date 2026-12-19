"""4-lane ES-ES subtitle review/correction window (pywebview + OpenCode API).

The muxer writes session.json (videos, embedded sources, selection) and opens
this viewer with --session. The Result lane previews an embedded source until
the user runs a correction (EN/LATAM witnesses + ES-ES source) with the shared
core; the corrected track can then be muxed as a new 'ES-ES Fixed' track.
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable

if "__file__" in globals():
    _FILE_DIR = os.path.dirname(os.path.abspath(__file__))
else:
    _FILE_DIR = os.getcwd()

if getattr(sys, "frozen", False):
    _EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    _FROZEN_PKG_DIR = os.path.join(
        _EXE_DIR, "packages", "Tabs", "SubtitleTab", "Widgets", "CrSubfix"
    )
    _HERE = _EXE_DIR
    for _candidate in (
        _EXE_DIR,
        _FROZEN_PKG_DIR,
        os.path.join(
            _EXE_DIR, "lib", "packages", "Tabs", "SubtitleTab", "Widgets", "CrSubfix"
        ),
    ):
        if os.path.isdir(os.path.join(_candidate, "web")):
            _HERE = _candidate
            break
else:
    _HERE = _FILE_DIR

_COMPARE_ENGINE = os.path.join(os.path.dirname(_HERE), "Compare", "engine")
_ENGINE = os.path.join(_HERE, "engine")
for _path in (_COMPARE_ENGINE, _ENGINE, _HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

try:
    import webview
except ImportError:
    webview = None

try:
    from packages.Startup.I18n import catalog_snapshot, set_language, tr
except ImportError:
    _SOURCE_ROOT = os.path.abspath(
        os.path.join(_HERE, "..", "..", "..", "..", "..")
    )
    if _SOURCE_ROOT not in sys.path:
        sys.path.insert(0, _SOURCE_ROOT)
    try:
        from packages.Startup.I18n import catalog_snapshot, set_language, tr
    except ImportError:  # pragma: no cover - last-resort standalone fallback

        def tr(text, **params):
            return text.format(**params) if params else text

        def set_language(_language):
            return None

        def catalog_snapshot():
            return "en", {}


from core.cache import CorrectionCache
from core.correct import correct_cues
from core.document import build_subtitle
from core.mux import default_output_path, mux_corrected_track
from core.provider import (
    OpenCodeProvider,
    ProviderCancelled,
    ProviderError,
    clear_provider_api_key,
    get_models_catalog,
    load_provider_settings,
    resolve_provider_config,
    set_provider_api_key,
    set_provider_favorite,
    set_provider_model,
    set_provider_paygo_fallback,
)
from core.report import build_report, write_report_files
from lanes import LANES, group_lanes
from mkv_sparse import FastReadError, fast_extract
from mkv_tools import extract_track_progress, list_sub_tracks
from subs import Cue, parse_sub_file

BASE_DIR = _HERE
WEB_DIR = os.path.join(BASE_DIR, "web")

_cache_log = logging.getLogger(__name__)

CACHE_DIR = os.path.join(tempfile.gettempdir(), "crsubfix_subs_cache")
CACHE_TTL_DAYS = 7
CACHE_MAX_FILES = 1000

DEFAULT_VIEW_SETTINGS = {
    "textSize": 12.5,
    "timeSize": 10.0,
    "heightMode": "max",
    "maxLines": 3,
    "expandCompact": False,
}


def _appdata_dir() -> str:
    app_data = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(app_data, "MKV Muxing Batch GUI")


def _settings_path() -> str:
    return os.path.join(_appdata_dir(), "CrSubfixSettings.json")


def _output_root() -> str:
    return os.path.join(_appdata_dir(), "CrSubfixOutput")


def cleanup_outputs(max_age_days: int = 7, keep_newest: int = 40) -> None:
    """Best-effort pruning of generated corrected tracks and reports."""
    root = _output_root()
    if not os.path.isdir(root):
        return
    now = time.time()
    dirs = []
    try:
        entries = os.listdir(root)
    except OSError:
        return
    for name in entries:
        folder = os.path.join(root, name)
        try:
            if not os.path.isdir(folder):
                continue
            dirs.append((os.path.getmtime(folder), folder))
        except OSError:
            continue
    dirs.sort()
    for position, (mtime, folder) in enumerate(dirs):
        too_old = (now - mtime) > max_age_days * 86400
        too_many = (len(dirs) - position) > keep_newest
        if not (too_old or too_many):
            continue
        try:
            shutil.rmtree(folder)
        except OSError:
            _cache_log.warning("Could not prune cr-subfix output %s", folder, exc_info=True)


def _sanitize_settings(raw: object) -> dict:
    data = raw if isinstance(raw, dict) else {}
    try:
        text_size = float(data.get("textSize", DEFAULT_VIEW_SETTINGS["textSize"]))
    except (TypeError, ValueError):
        text_size = float(DEFAULT_VIEW_SETTINGS["textSize"])
    try:
        time_size = float(data.get("timeSize", DEFAULT_VIEW_SETTINGS["timeSize"]))
    except (TypeError, ValueError):
        time_size = float(DEFAULT_VIEW_SETTINGS["timeSize"])
    height_mode = str(data.get("heightMode") or DEFAULT_VIEW_SETTINGS["heightMode"])
    if height_mode not in ("max", "fixed"):
        height_mode = "max"
    try:
        max_lines = int(data.get("maxLines", DEFAULT_VIEW_SETTINGS["maxLines"]))
    except (TypeError, ValueError):
        max_lines = int(DEFAULT_VIEW_SETTINGS["maxLines"])
    if max_lines not in (0, 2, 3, 4, 5):
        max_lines = int(DEFAULT_VIEW_SETTINGS["maxLines"])
    if height_mode == "fixed" and max_lines == 0:
        max_lines = 3
    return {
        "textSize": min(22.0, max(10.0, text_size)),
        "timeSize": min(16.0, max(8.0, time_size)),
        "heightMode": height_mode,
        "maxLines": max_lines,
        "expandCompact": bool(data.get("expandCompact", False)),
    }


def load_view_settings() -> dict:
    path = _settings_path()
    try:
        with open(path, "r", encoding="utf-8") as settings_file:
            return _sanitize_settings(json.load(settings_file))
    except (OSError, ValueError):
        return dict(DEFAULT_VIEW_SETTINGS)


def save_view_settings(raw: object) -> dict:
    settings = _sanitize_settings(raw)
    path = _settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as settings_file:
            json.dump(settings, settings_file, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        _cache_log.warning("Could not save cr-subfix settings", exc_info=True)
    return settings


def cleanup_cache(max_age_days: int | None = None) -> tuple[int, float]:
    """Drop stale extractions and cap the total. Return (removed, mb)."""
    if max_age_days is None:
        max_age_days = CACHE_TTL_DAYS
    if not os.path.isdir(CACHE_DIR):
        return 0, 0.0
    n, freed = 0, 0
    entries = []
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        _cache_log.warning("Could not list cr-subfix subtitle cache", exc_info=True)
        return 0, 0.0
    for name in names:
        file_path = os.path.join(CACHE_DIR, name)
        try:
            if not os.path.isfile(file_path):
                continue
            entries.append((os.path.getmtime(file_path), file_path))
        except OSError:
            _cache_log.warning(
                "Could not inspect cache file %s", file_path, exc_info=True
            )
            continue
    now = time.time()
    remaining = []
    for mtime, file_path in entries:
        try:
            is_part = file_path.endswith(".part")
            ttl = 1 if is_part else max_age_days
            if now - mtime >= ttl * 86400:
                freed += os.path.getsize(file_path)
                os.remove(file_path)
                n += 1
            elif not is_part:
                remaining.append((mtime, file_path))
        except OSError:
            _cache_log.warning(
                "Could not remove stale cache file %s", file_path, exc_info=True
            )
            continue
    try:
        remaining.sort()
        for _, file_path in remaining[: max(0, len(remaining) - CACHE_MAX_FILES)]:
            try:
                freed += os.path.getsize(file_path)
                os.remove(file_path)
                n += 1
            except OSError:
                _cache_log.warning(
                    "Could not prune cache file %s", file_path, exc_info=True
                )
                continue
    except OSError:
        _cache_log.warning("Could not prune cr-subfix subtitle cache", exc_info=True)
    return n, freed / 1048576


def ext_for_codec(codec_id: str) -> str:
    codec = (codec_id or "").upper()
    return ".ass" if ("ASS" in codec or "SSA" in codec) else ".srt"


def ep_label(idx: int, video_path: str, max_len: int = 84) -> str:
    name = os.path.basename(video_path or "") or "..."
    if len(name) > max_len:
        name = name[: max_len - 1] + "..."
    return f"{idx + 1:02d} - {name}"


def _norm_lang(code: object) -> str:
    value = str(code or "").strip().lower()
    return {"es": "spa", "spa-es": "es-es", "en": "eng"}.get(value, value)


def _source_varies(source: dict) -> bool:
    return "[varies" in str(source.get("label") or "").lower()


def _track_language_matches(track: dict, source: dict) -> bool:
    wanted = _norm_lang(source.get("language_code"))
    if not wanted:
        return True
    values = {
        _norm_lang(track.get("language_ietf")),
        _norm_lang(track.get("language")),
    }
    return wanted in values


def _source_name(source: dict) -> str:
    if _source_varies(source):
        return ""
    return str(source.get("track_name") or "").strip().lower()


def _track_name_matches(track: dict, source: dict) -> bool | None:
    """True/False when the source has a concrete name, None when unnamed."""
    wanted_name = _source_name(source)
    if not wanted_name:
        return None
    return str(track.get("name") or "").strip().lower() == wanted_name


def _find_track(tracks: list[dict], source: dict) -> dict | None:
    tid = str(source.get("tid") or "")
    for track in tracks:
        if str(track.get("id")) != tid:
            continue
        name_ok = _track_name_matches(track, source)
        if _track_language_matches(track, source) and name_ok is not False:
            return track

    wanted_name = _source_name(source)
    if wanted_name:
        matches = [
            track
            for track in tracks
            if str(track.get("name") or "").strip().lower() == wanted_name
            and _track_language_matches(track, source)
        ]
        if len(matches) == 1:
            return matches[0]

    wanted = _norm_lang(source.get("language_code"))
    if wanted:
        matches = [
            track
            for track in tracks
            if wanted
            in {
                _norm_lang(track.get("language_ietf")),
                _norm_lang(track.get("language")),
            }
        ]
        if len(matches) == 1:
            return matches[0]
    return None


def _source_from_raw(item: dict) -> dict | None:
    if not isinstance(item, dict):
        return None
    tid = str(item.get("tid") or "").strip()
    if not tid:
        return None
    return {
        "id": str(item.get("id") or f"int:{tid}"),
        "tid": tid,
        "label": str(item.get("label") or f"TID {tid}"),
        "language_code": str(item.get("language_code") or ""),
        "language": str(item.get("language") or ""),
        "track_name": str(item.get("track_name") or ""),
        "codec": str(item.get("codec") or ""),
    }


def load_session_file(path: str) -> dict:
    """Read and sanitize a cr-subfix session.json (raise TypeError)."""
    with open(path, "r", encoding="utf-8") as session_file:
        data = json.load(session_file)
    if not isinstance(data, dict):
        raise TypeError("session.json: root must be an object.")
    raw_videos = data.get("videos", [])
    if not isinstance(raw_videos, list):
        raise TypeError("session.json: 'videos' must be a list.")
    videos = [str(item) for item in raw_videos]
    raw_sources = data.get("sources", [])
    if not isinstance(raw_sources, list):
        raise TypeError("session.json: 'sources' must be a list.")
    sources = []
    for item in raw_sources:
        source = _source_from_raw(item)
        if source is not None:
            sources.append(source)
    raw_selection = data.get("selection", {})
    selection_raw = raw_selection if isinstance(raw_selection, dict) else {}
    selection = {
        lane: str(selection_raw.get(lane) or "") for lane in LANES
    }
    options = data.get("options", {})
    if not isinstance(options, dict):
        options = {}
    return {
        "mode": "crsubfix",
        "videos": videos,
        "sources": sources,
        "selection": selection,
        "tool_dir": str(data.get("tool_dir") or ""),
        "lang": str(data.get("lang") or "en"),
        "options": options,
    }


class Api:
    def __init__(self) -> None:
        self._window = None
        self._lock = threading.Lock()
        self._extract_lock = threading.Lock()
        self._videos: list[str] = []
        self._sources: list[dict] = []
        self._selection = {lane: "" for lane in LANES}
        self._selection_seq = 0
        self._fast = True
        self._cache_ttl_days = CACHE_TTL_DAYS
        self._version = 0
        self._items: list[dict] = []
        self._view_settings = load_view_settings()
        self._track_paths: dict[tuple[int, int], dict[str, str]] = {}
        self._corrections: dict[int, dict] = {}
        self._corr_gen: dict[int, int] = {}
        self._mux: dict[int, dict] = {}
        self._correct_cache = CorrectionCache()

    # -- session ---------------------------------------------------------
    def load_session(
        self,
        videos: list[str],
        sources: list[dict],
        selection: dict,
        options: dict | None = None,
    ) -> None:
        with self._lock:
            self._videos = list(videos)
            self._sources = list(sources)
            valid_ids = {source["id"] for source in self._sources}
            self._selection = {
                lane: (
                    str((selection or {}).get(lane) or "")
                    if str((selection or {}).get(lane) or "") in valid_ids
                    else ""
                )
                for lane in LANES
            }
            self._selection_seq = 0
            options = options or {}
            self._fast = bool(options.get("fast", True))
            try:
                self._cache_ttl_days = max(
                    1, int(options.get("cacheTtl", CACHE_TTL_DAYS))
                )
            except (TypeError, ValueError):
                self._cache_ttl_days = CACHE_TTL_DAYS
            self._cancel_all_corrections_locked()
            self._track_paths.clear()
            self._version = 0
            self._items = [self._blank_item() for _ in self._videos]

    def _cancel_all_corrections_locked(self) -> None:
        for correction in self._corrections.values():
            event = correction.get("cancel")
            if event is not None:
                event.set()
        for mux_state in self._mux.values():
            event = mux_state.get("cancel")
            if event is not None:
                event.set()
        self._corrections.clear()
        self._mux.clear()

    def _discard_correction_locked(self, idx: int) -> None:
        correction = self._corrections.pop(idx, None)
        if correction is not None:
            event = correction.get("cancel")
            if event is not None:
                event.set()
        mux_state = self._mux.pop(idx, None)
        if mux_state is not None:
            event = mux_state.get("cancel")
            if event is not None:
                event.set()

    def _provider_summary(self) -> dict:
        config = resolve_provider_config()
        return {
            "model": config["model"],
            "models": list(config.get("models") or []),
            "hasKey": bool(config.get("hasKey")),
            "hasSavedKey": bool(config.get("hasSavedKey")),
            "keySource": config.get("keySource") or "",
            "baseUrl": config.get("baseUrl") or "",
            "allowPaygoFallback": bool(config.get("allowPaygoFallback")),
            "allowPaygoSource": config.get("allowPaygoSource") or "settings",
            "favorites": list(config.get("favorites") or []),
        }

    def _public_correction(self, idx: int) -> dict:
        correction = self._corrections.get(idx)
        if not correction or correction.get("version") != self._version:
            return {"status": "idle"}
        out = {
            "status": correction.get("status", "idle"),
            "progress": dict(correction.get("progress") or {}),
        }
        if correction.get("error"):
            out["error"] = correction["error"]
        if correction.get("status") == "ready":
            out["stats"] = correction.get("stats")
            out["report"] = correction.get("report")
            out["fixed"] = True
        return out

    def _public_mux(self, idx: int) -> dict:
        state = self._mux.get(idx)
        if not state or state.get("version") != self._version:
            return {"status": "idle"}
        out = {
            "status": state.get("status", "idle"),
            "pct": int(state.get("pct") or 0),
            "out_path": state.get("out_path") or "",
        }
        if state.get("error"):
            out["error"] = state["error"]
        if state.get("status") == "ready":
            out["report_json"] = state.get("report_json") or ""
            out["report_md"] = state.get("report_md") or ""
        return out

    def _blank_item(self) -> dict:
        return {
            "version": -1,
            "gen": 0,
            "loading": False,
            "result": None,
            "error": None,
            "progress": {"stage": "idle", "lane": "", "pct": -1},
        }

    # -- web API ---------------------------------------------------------
    def ui_i18n(self) -> dict:
        language, strings = catalog_snapshot()
        return {"lang": language, "strings": strings}

    def ui_state(self) -> dict:
        with self._lock:
            state = {
                "episodes": [
                    {"idx": i, "label": ep_label(i, path)}
                    for i, path in enumerate(self._videos)
                ],
                "sources": list(self._sources),
                "selection": dict(self._selection),
                "settings": dict(self._view_settings),
            }
        state["provider"] = self._provider_summary()
        return state

    def ui_save_settings(self, settings: dict) -> dict:
        saved = save_view_settings(settings)
        with self._lock:
            self._view_settings = saved
        return {"ok": True, "settings": dict(saved)}

    def ui_set_model(self, model: str) -> dict:
        clean = str(model or "").strip()[:100]
        if not clean or any(not 33 <= ord(ch) <= 126 for ch in clean):
            return {"error": tr("Invalid model")}
        set_provider_model(clean)
        if load_provider_settings().get("model") != clean:
            return {"error": tr("Could not save provider settings.")}
        return {"ok": True, "provider": self._provider_summary()}

    def ui_set_api_key(self, key: str) -> dict:
        if not isinstance(key, str):
            return {"error": tr("Invalid API key")}
        clean = key.strip()
        if (
            not clean
            or len(clean) > 300
            or any(not 33 <= ord(ch) <= 126 for ch in clean)
        ):
            return {"error": tr("Invalid API key")}
        set_provider_api_key(clean)
        if load_provider_settings().get("apiKey") != clean:
            return {"error": tr("Could not save API key.")}
        return {"ok": True, "provider": self._provider_summary()}

    def ui_clear_api_key(self) -> dict:
        clear_provider_api_key()
        if load_provider_settings().get("apiKey"):
            return {"error": tr("Could not save provider settings.")}
        return {"ok": True, "provider": self._provider_summary()}

    def ui_set_paygo_fallback(self, enabled: bool) -> dict:
        value = bool(enabled)
        set_provider_paygo_fallback(value)
        if bool(load_provider_settings().get("allowPaygoFallback")) != value:
            return {"error": tr("Could not save provider settings.")}
        return {"ok": True, "provider": self._provider_summary()}

    def ui_list_models(self, force: bool = False) -> dict:
        try:
            data = get_models_catalog(force=bool(force))
        except Exception as exc:  # noqa: BLE001 - report catalog failures
            _cache_log.warning("Could not load model catalog", exc_info=True)
            config = resolve_provider_config()
            fallback_ids: list[str] = []
            for model_id in [
                str(config.get("model") or ""),
                *[str(item or "") for item in (config.get("models") or [])],
                *[str(item or "") for item in (config.get("favorites") or [])],
            ]:
                model_id = model_id.strip()[:100]
                if model_id and model_id not in fallback_ids:
                    fallback_ids.append(model_id)
            return {
                "models": [
                    {"id": model_id, "name": model_id, "origins": ["local"]}
                    for model_id in fallback_ids
                ],
                "favorites": list(config.get("favorites") or []),
                "source": "builtin",
                "fetched_at": 0,
                "partial": True,
                "error": tr(
                    "Could not load the model list: {error}", error=exc
                ),
            }
        data["favorites"] = list(
            load_provider_settings().get("favorites") or []
        )
        return data

    def ui_set_favorite(self, model: str, favorite: bool) -> dict:
        clean = str(model or "").strip()[:100]
        if not clean or any(not 33 <= ord(ch) <= 126 for ch in clean):
            return {"error": tr("Invalid model")}
        value = bool(favorite)
        set_provider_favorite(clean, value)
        favorites = list(load_provider_settings().get("favorites") or [])
        if (clean in favorites) != value:
            return {"error": tr("Could not save provider settings.")}
        return {
            "ok": True,
            "favorites": favorites,
            "provider": self._provider_summary(),
        }

    def ui_set_selection(self, selection: dict, seq: int | None = None) -> dict:
        if not isinstance(selection, dict):
            return {"error": tr("Invalid selection")}
        try:
            seq_value = int(seq) if seq is not None else None
        except (TypeError, ValueError):
            seq_value = None
        stale = False
        with self._lock:
            if seq_value is not None and seq_value < self._selection_seq:
                stale = True
            else:
                if seq_value is not None:
                    self._selection_seq = seq_value
                valid_ids = {source["id"] for source in self._sources}
                next_sel = {}
                for lane in LANES:
                    value = str(selection.get(lane) or "")
                    if value and value not in valid_ids:
                        return {"error": tr("Unknown source: {source}", source=value)}
                    next_sel[lane] = value
                if next_sel != self._selection:
                    self._selection = next_sel
                    self._version += 1
                    self._cancel_all_corrections_locked()
                    self._track_paths.clear()
                    self._items = [self._blank_item() for _ in self._videos]
        state = self.ui_state()
        if stale:
            state["stale"] = True
        else:
            state["ok"] = True
        return state

    def ui_request(self, idx: int, force: bool = False) -> dict:
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": tr("Invalid episode index")}
        with self._lock:
            if idx < 0 or idx >= len(self._videos):
                return {"error": tr("Invalid episode index")}
            item = self._items[idx]
            if item["version"] == self._version and not force:
                if item["loading"]:
                    return {"status": "pending"}
                if item["result"] is not None:
                    return {"status": "ready"}
                if item["error"]:
                    return {"status": "error", "error": item["error"]}
            version = self._version
            self._discard_correction_locked(idx)
            generation = int(item.get("gen", 0)) + 1
            new_item = self._blank_item()
            new_item["version"] = version
            new_item["gen"] = generation
            new_item["loading"] = True
            new_item["progress"] = {"stage": "start", "lane": "", "pct": -1}
            self._items[idx] = new_item
            video_path = self._videos[idx]
            selection = dict(self._selection)
            sources_by_id = {source["id"]: source for source in self._sources}
            fast = self._fast
            ttl_days = self._cache_ttl_days

        thread = threading.Thread(
            target=self._bg_load,
            args=(
                idx,
                version,
                generation,
                video_path,
                selection,
                sources_by_id,
                fast,
                ttl_days,
            ),
            daemon=True,
        )
        thread.start()
        return {"status": "pending"}

    def ui_get(self, idx: int) -> dict:
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"status": "none"}
        with self._lock:
            if idx < 0 or idx >= len(self._items):
                return {"status": "none"}
            item = self._items[idx]
            if item["version"] != self._version:
                return {"status": "idle"}
            if item["loading"]:
                return {"status": "pending", "progress": dict(item["progress"])}
            if item["error"]:
                return {"status": "error", "error": item["error"]}
            if item["result"] is not None:
                return {
                    "status": "ready",
                    "episode": item["result"],
                    "correction": self._public_correction(idx),
                    "mux": self._public_mux(idx),
                }
            return {"status": "idle"}

    def ui_correct(self, idx: int, model: str | None = None) -> dict:
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": tr("Invalid episode index")}
        if model and str(model).strip():
            set_provider_model(str(model).strip())
        config = resolve_provider_config()
        with self._lock:
            if idx < 0 or idx >= len(self._videos):
                return {"error": tr("Invalid episode index")}
            item = self._items[idx]
            if (
                item["version"] != self._version
                or item["loading"]
                or item["result"] is None
            ):
                return {"error": tr("Load the episode before correcting.")}
            mux_state = self._mux.get(idx)
            if (
                mux_state
                and mux_state.get("version") == self._version
                and mux_state.get("status") == "running"
            ):
                return {"error": tr("Wait for the current mux to finish.")}
            existing = self._corrections.get(idx)
            if existing and existing.get("version") == self._version:
                if existing.get("status") == "running":
                    return {"status": "pending"}
                if existing.get("status") == "ready":
                    if str(existing.get("model") or "") == str(config["model"]):
                        return {
                            "status": "ready",
                            "correction": self._public_correction(idx),
                        }
                    # Model changed: discard the old correction and run again.
                    self._discard_correction_locked(idx)
            selection = dict(self._selection)
            if not selection.get("es"):
                return {"error": tr("Select an ES-ES source track.")}
            if not selection.get("en") and not selection.get("lat"):
                return {
                    "error": tr(
                        "Select at least one witness track (EN or LATAM) to correct."
                    )
                }
            paths = dict(self._track_paths.get((idx, self._version)) or {})
            if not paths.get("es"):
                return {
                    "error": tr(
                        "The ES-ES track is not loaded for this episode. Press Reload."
                    )
                }
            for lane in ("en", "lat"):
                if selection.get(lane) and not paths.get(lane):
                    return {
                        "error": tr(
                            "The selected {lane} witness track is not loaded for "
                            "this episode. Press Reload.",
                            lane=lane.upper(),
                        )
                    }
            if not config.get("hasKey"):
                return {
                    "error": tr(
                        "No OpenCode API key found. Set OPENCODE_API_KEY or sign in "
                        "with OpenCode, then reopen the window."
                    )
                }
            generation = int(self._corr_gen.get(idx, 0)) + 1
            self._corr_gen[idx] = generation
            cancel_event = threading.Event()
            self._corrections[idx] = {
                "status": "running",
                "version": self._version,
                "generation": generation,
                "model": config["model"],
                "progress": {
                    "pct": 0,
                    "message": tr("Starting…"),
                    "stage": "correct",
                },
                "cancel": cancel_event,
                "error": None,
                "stats": None,
                "report": None,
                "fixed_path": None,
                "report_path": None,
                "report_md": None,
            }
            self._mux.pop(idx, None)
            version = self._version
            video_path = self._videos[idx]
            sources_by_id = {source["id"]: source for source in self._sources}
            labels: dict[str, str] = {}
            for lane in ("es", "en", "lat"):
                source = sources_by_id.get(selection.get(lane) or "")
                if source:
                    labels[lane] = str(source.get("label") or source.get("tid") or "")
        thread = threading.Thread(
            target=self._bg_correct,
            args=(
                idx,
                version,
                generation,
                video_path,
                paths,
                selection,
                labels,
                config,
                cancel_event,
            ),
            daemon=True,
        )
        thread.start()
        return {"status": "pending"}

    def ui_cancel_correct(self, idx: int) -> dict:
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": tr("Invalid episode index")}
        with self._lock:
            correction = self._corrections.get(idx)
            if not correction or correction.get("status") != "running":
                return {"ok": False}
            event = correction.get("cancel")
            if event is not None:
                event.set()
            correction["progress"] = {
                "pct": int((correction.get("progress") or {}).get("pct") or 0),
                "message": tr("Cancelling…"),
                "stage": "correct",
            }
            return {"ok": True}

    def ui_choose_folder(self, idx: int, title: str = "") -> dict:
        if webview is None or self._window is None:
            return {"path": ""}
        try:
            index = int(idx)
        except (TypeError, ValueError):
            index = 0
        video_dir = ""
        with self._lock:
            if 0 <= index < len(self._videos):
                video_dir = os.path.dirname(self._videos[index])
        try:
            result = self._window.create_file_dialog(
                webview.FOLDER_DIALOG,
                directory=video_dir,
                allow_multiple=False,
            )
        except Exception as exc:  # noqa: BLE001 - dialog failure reported to UI
            _cache_log.warning("Folder dialog failed", exc_info=True)
            return {"error": tr("Could not open folder dialog: {error}", error=exc)}
        if not result:
            return {"path": ""}
        if isinstance(result, (list, tuple)):
            return {"path": str(result[0]) if result else ""}
        return {"path": str(result)}

    def ui_mux(self, idx: int, out_dir: str = "") -> dict:
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": tr("Invalid episode index")}
        with self._lock:
            if idx < 0 or idx >= len(self._videos):
                return {"error": tr("Invalid episode index")}
            correction = self._corrections.get(idx)
            if (
                not correction
                or correction.get("version") != self._version
                or correction.get("status") != "ready"
            ):
                return {"error": tr("Correct the episode before muxing.")}
            fixed_path = str(correction.get("fixed_path") or "")
            if not fixed_path or not os.path.isfile(fixed_path):
                return {
                    "error": tr("Corrected subtitle file is missing. Correct again.")
                }
            existing = self._mux.get(idx)
            if existing and existing.get("status") == "running":
                return {"status": "pending"}
            video_path = self._videos[idx]
            target_dir = str(out_dir or "").strip() or os.path.dirname(video_path)
            if not os.path.isdir(target_dir):
                try:
                    os.makedirs(target_dir, exist_ok=True)
                except OSError as exc:
                    return {
                        "error": tr("Could not create output folder: {error}", error=exc)
                    }
            out_path = default_output_path(video_path, target_dir)
            version = self._version
            mux_gen = int(self._corr_gen.get(idx, 0)) + 1
            self._corr_gen[idx] = mux_gen
            cancel_event = threading.Event()
            report_json = str(correction.get("report_path") or "")
            report_md = str(correction.get("report_md") or "")
            self._mux[idx] = {
                "status": "running",
                "version": version,
                "generation": mux_gen,
                "pct": 0,
                "out_path": str(out_path),
                "error": None,
                "cancel": cancel_event,
                "report_json": report_json,
                "report_md": report_md,
            }
        thread = threading.Thread(
            target=self._bg_mux,
            args=(
                idx,
                version,
                mux_gen,
                video_path,
                fixed_path,
                str(out_path),
                report_json,
                report_md,
                cancel_event,
            ),
            daemon=True,
        )
        thread.start()
        return {"status": "pending"}

    # -- worker ----------------------------------------------------------
    def _set_progress(
        self, idx: int, version: int, generation: int, payload: dict
    ) -> None:
        with self._lock:
            if version != self._version or idx >= len(self._items):
                return
            item = self._items[idx]
            if (
                item["version"] == version
                and item.get("gen") == generation
                and item["loading"]
            ):
                item["progress"] = dict(payload)

    def _bg_load(
        self,
        idx: int,
        version: int,
        generation: int,
        video_path: str,
        selection: dict,
        sources_by_id: dict,
        fast: bool,
        ttl_days: int,
    ) -> None:
        def progress_cb(stage: str, lane: str, pct: int) -> None:
            self._set_progress(
                idx,
                version,
                generation,
                {"stage": stage, "lane": lane, "pct": int(pct)},
            )

        track_paths: dict[str, str] = {}
        try:
            result, error, track_paths = self._compute_episode(
                idx,
                video_path,
                selection,
                sources_by_id,
                fast,
                ttl_days,
                progress_cb,
            )
        except Exception as exc:  # noqa: BLE001 - report unexpected viewer failures
            result, error = None, tr("Unexpected error: {error}", error=exc)
            track_paths = {}
        with self._lock:
            if version != self._version or idx >= len(self._items):
                return
            item = self._items[idx]
            if item["version"] != version or item.get("gen") != generation:
                return
            item["loading"] = False
            item["error"] = error
            item["result"] = result
            if result is not None and track_paths:
                self._track_paths[(idx, version)] = track_paths

    def _corr_progress(
        self,
        idx: int,
        version: int,
        generation: int,
        pct: int,
        message: str,
    ) -> None:
        with self._lock:
            correction = self._corrections.get(idx)
            if (
                not correction
                or correction.get("version") != version
                or correction.get("generation") != generation
                or correction.get("status") != "running"
            ):
                return
            correction["progress"] = {
                "pct": int(pct),
                "message": str(message),
                "stage": "correct",
            }

    def _mark_correction_cancelled(
        self, idx: int, version: int, generation: int
    ) -> None:
        with self._lock:
            correction = self._corrections.get(idx)
            if (
                not correction
                or correction.get("version") != version
                or correction.get("generation") != generation
            ):
                return
            correction["status"] = "cancelled"
            correction["cancel"] = None
            correction["error"] = None
            correction["progress"] = {
                "pct": 0,
                "message": tr("Cancelled"),
                "stage": "correct",
            }

    def _mark_correction_error(
        self, idx: int, version: int, generation: int, message: str
    ) -> None:
        with self._lock:
            correction = self._corrections.get(idx)
            if (
                not correction
                or correction.get("version") != version
                or correction.get("generation") != generation
            ):
                return
            correction["status"] = "error"
            correction["error"] = message
            correction["cancel"] = None

    def _bg_correct(
        self,
        idx: int,
        version: int,
        generation: int,
        video_path: str,
        paths: dict,
        selection: dict,
        labels: dict,
        config: dict,
        cancel_event: threading.Event,
    ) -> None:
        def progress_cb(pct: int, message: str) -> None:
            self._corr_progress(idx, version, generation, pct, message)

        try:
            with self._lock:
                base = None
                if 0 <= idx < len(self._items):
                    item = self._items[idx]
                    if item.get("version") == version and isinstance(
                        item.get("result"), dict
                    ):
                        base = item["result"]
                base_warnings = list((base or {}).get("warnings") or [])
            es_path = paths.get("es") or ""
            if not es_path or not os.path.isfile(es_path):
                raise ProviderError(
                    tr("The extracted ES-ES track is missing. Press Reload.")
                )
            es_cues = parse_sub_file(es_path)
            en_path = paths.get("en") or ""
            lat_path = paths.get("lat") or ""
            en_cues = (
                parse_sub_file(en_path)
                if en_path and os.path.isfile(en_path)
                else []
            )
            lat_cues = (
                parse_sub_file(lat_path)
                if lat_path and os.path.isfile(lat_path)
                else []
            )
            if not es_cues:
                raise ProviderError(
                    tr("The extracted ES-ES track has no dialogue lines.")
                )
            provider = OpenCodeProvider(
                model=config["model"],
                base_url=config["baseUrl"],
                api_key=config["apiKey"],
                on_event=lambda kind, message: _cache_log.info(
                    "cr-subfix provider [%s] %s", kind, message
                ),
            )
            source_key = self._correction_source_key(
                video_path, version, selection, paths
            )
            correction_data = correct_cues(
                {"es": es_cues, "en": en_cues, "lat": lat_cues},
                provider,
                source_key=source_key,
                cache=self._correct_cache,
                cancel=cancel_event.is_set,
                on_progress=progress_cb,
                episode_label=ep_label(idx, video_path),
                model=config["model"],
            )
            if cancel_event.is_set():
                raise ProviderCancelled("cancelled")
            changes: dict[int, dict] = correction_data.get("changes") or {}
            replacements = {
                int(cue_id): change["es"] for cue_id, change in changes.items()
            }
            digest = self._correction_output_key(
                video_path, version, selection, paths, config["model"]
            )
            ep_dir = os.path.join(_output_root(), digest)
            os.makedirs(ep_dir, exist_ok=True)
            fixed_ext = os.path.splitext(es_path)[1].lower() or ".ass"
            fixed_path = os.path.join(ep_dir, "ES-ES Fixed" + fixed_ext)
            build_subtitle(es_path, replacements, fixed_path)
            report = build_report(
                episode_label=ep_label(idx, video_path),
                video_path=video_path,
                tracks=labels,
                changes=changes,
                correction=correction_data,
                total_es_cues=len(es_cues),
            )
            report_json, report_md = write_report_files(report, ep_dir, "ES-ES Fixed")
            fixed_cues = [
                Cue(
                    idx=cue.idx,
                    start=cue.start,
                    end=cue.end,
                    style=cue.style,
                    name=cue.name,
                    raw=replacements.get(cue.idx, cue.raw),
                )
                for cue in es_cues
            ]
            grouped = group_lanes(
                {
                    "en": en_cues,
                    "lat": lat_cues,
                    "es": es_cues,
                    "result": fixed_cues,
                }
            )
            reason_map = {
                int(cue_id): str(change.get("reason") or "")
                for cue_id, change in changes.items()
            }
            for row in grouped["rows"]:
                row_reasons: list[str] = []
                for cell in row["cells"].get("result") or []:
                    cue_reason = reason_map.get(int(cell.get("idx", -1)))
                    if cue_reason and cue_reason not in row_reasons:
                        row_reasons.append(cue_reason)
                if row_reasons:
                    row["reason"] = ", ".join(row_reasons)
            usage = correction_data.get("usage") or {}
            reasons_hist: dict[str, int] = {}
            for change in changes.values():
                reason = str(change.get("reason") or "inventada")
                reasons_hist[reason] = reasons_hist.get(reason, 0) + 1
            reasons_sorted = dict(
                sorted(reasons_hist.items(), key=lambda pair: (-pair[1], pair[0]))
            )
            stats = dict(grouped["stats"])
            stats["reasons"] = reasons_sorted
            correction_stats = {
                "changes": len(changes),
                "reasons": reasons_sorted,
                "model": config["model"],
                "models": list(usage.get("models") or []),
                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                "completion_tokens": int(usage.get("completion_tokens") or 0),
                "calls": int(usage.get("calls") or 0),
                "cached_blocks": int(usage.get("cached_blocks") or 0),
                "blocks": int(correction_data.get("blocks_total") or 0),
                "violations": len(correction_data.get("violations") or []),
                "elapsed_s": usage.get("elapsed_s"),
            }
            warnings = list(base_warnings)
            if correction_stats["violations"]:
                warnings.append(
                    tr(
                        "{count} proposed fixes were rejected by QA and left intact.",
                        count=correction_stats["violations"],
                    )
                )
            if cancel_event.is_set():
                raise ProviderCancelled("cancelled")
            episode = {
                "idx": idx,
                "short": ep_label(idx, video_path),
                "video": os.path.basename(video_path),
                "rows": grouped["rows"],
                "stats": stats,
                "warnings": warnings,
                "result_fallback": False,
                "result_fallback_reason": "",
                "corrected": True,
                "correction_stats": correction_stats,
            }
            with self._lock:
                correction = self._corrections.get(idx)
                if (
                    not correction
                    or correction.get("version") != version
                    or correction.get("generation") != generation
                    or version != self._version
                ):
                    return
                if cancel_event.is_set():
                    correction.update(
                        {
                            "status": "cancelled",
                            "cancel": None,
                            "error": None,
                            "progress": {
                                "pct": 0,
                                "message": tr("Cancelled"),
                                "stage": "correct",
                            },
                        }
                    )
                    return
                item = self._items[idx]
                if item.get("version") == version:
                    item["result"] = episode
                correction.update(
                    {
                        "status": "ready",
                        "result": episode,
                        "fixed_path": fixed_path,
                        "report_path": report_json,
                        "report_md": report_md,
                        "report": report,
                        "stats": correction_stats,
                        "progress": {
                            "pct": 100,
                            "message": tr("Done"),
                            "stage": "correct",
                        },
                        "cancel": None,
                    }
                )
        except ProviderCancelled:
            self._mark_correction_cancelled(idx, version, generation)
        except Exception as exc:  # noqa: BLE001 - report correction failures
            if cancel_event.is_set():
                self._mark_correction_cancelled(idx, version, generation)
                return
            _cache_log.warning(
                "cr-subfix correction failed for episode %s", idx, exc_info=True
            )
            self._mark_correction_error(
                idx,
                version,
                generation,
                tr("Correction failed: {error}", error=exc),
            )

    def _bg_mux(
        self,
        idx: int,
        version: int,
        generation: int,
        video_path: str,
        fixed_path: str,
        out_path: str,
        report_json: str,
        report_md: str,
        cancel_event: threading.Event,
    ) -> None:
        def progress_cb(pct: int) -> None:
            with self._lock:
                state = self._mux.get(idx)
                if (
                    state
                    and state.get("version") == version
                    and state.get("generation") == generation
                    and state.get("status") == "running"
                ):
                    state["pct"] = int(pct)

        try:
            out, error = mux_corrected_track(
                video_path,
                fixed_path,
                out_path,
                on_progress=progress_cb,
                cancel=cancel_event.is_set,
            )
            if cancel_event.is_set():
                return
            if error or not out:
                raise RuntimeError(error or tr("mkvmerge failed"))
            base = os.path.splitext(out)[0]
            out_report_json = base + ".report.json"
            out_report_md = base + ".report.md"
            try:
                if (
                    report_json
                    and os.path.isfile(report_json)
                    and os.path.abspath(report_json) != os.path.abspath(out_report_json)
                ):
                    shutil.copyfile(report_json, out_report_json)
                if (
                    report_md
                    and os.path.isfile(report_md)
                    and os.path.abspath(report_md) != os.path.abspath(out_report_md)
                ):
                    shutil.copyfile(report_md, out_report_md)
            except OSError as exc:
                _cache_log.warning(
                    "Could not copy report next to muxed MKV: %s", exc
                )
            with self._lock:
                state = self._mux.get(idx)
                if (
                    state
                    and state.get("version") == version
                    and state.get("generation") == generation
                    and version == self._version
                ):
                    state.update(
                        {
                            "status": "ready",
                            "pct": 100,
                            "out_path": out,
                            "error": None,
                            "report_json": (
                                out_report_json
                                if os.path.isfile(out_report_json)
                                else report_json
                            ),
                            "report_md": (
                                out_report_md
                                if os.path.isfile(out_report_md)
                                else report_md
                            ),
                        }
                    )
        except Exception as exc:  # noqa: BLE001 - report mux failures
            if cancel_event.is_set():
                return
            _cache_log.warning(
                "cr-subfix mux failed for episode %s", idx, exc_info=True
            )
            with self._lock:
                state = self._mux.get(idx)
                if (
                    state
                    and state.get("version") == version
                    and state.get("generation") == generation
                ):
                    state["status"] = "error"
                    state["error"] = tr("Mux failed: {error}", error=exc)

    @staticmethod
    def _correction_source_key(
        video_path: str,
        version: int,
        selection: dict,
        paths: dict,
    ) -> str:
        parts = [os.path.abspath(video_path), f"v{version}"]
        try:
            stat = os.stat(video_path)
            parts.extend([str(stat.st_size), str(stat.st_mtime_ns)])
        except OSError:
            parts.append("missing-stat")
        for lane in ("es", "en", "lat"):
            parts.append(f"{lane}:{selection.get(lane) or ''}:{paths.get(lane) or ''}")
        return "|".join(parts)

    @staticmethod
    def _correction_output_key(
        video_path: str,
        version: int,
        selection: dict,
        paths: dict,
        model: str,
    ) -> str:
        payload = json.dumps(
            {
                "video": os.path.abspath(video_path),
                "version": version,
                "selection": selection,
                "paths": paths,
                "model": model,
            },
            sort_keys=True,
        )
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]

    def _compute_episode(
        self,
        idx: int,
        video_path: str,
        selection: dict,
        sources_by_id: dict,
        fast: bool,
        ttl_days: int,
        progress_cb: Callable[[str, str, int], None],
    ) -> tuple[dict | None, str | None, dict]:
        if not os.path.isfile(video_path):
            return None, tr("Video file not found: {path}", path=video_path), {}
        progress_cb("tracks", "", -1)
        tracks, error = list_sub_tracks(video_path)
        if error:
            return None, error, {}
        if not tracks:
            return None, tr("The MKV has no subtitle tracks"), {}
        selected_sources = {
            lane: sources_by_id.get(selection.get(lane) or "")
            for lane in LANES
            if selection.get(lane)
        }
        if "es" not in selected_sources or selected_sources["es"] is None:
            return None, tr("Select an ES-ES source track."), {}
        lanes_to_load = [lane for lane in LANES if lane in selected_sources]
        total_lanes = max(1, len(lanes_to_load))
        cues = {}
        warnings: list[str] = []
        track_paths: dict[str, str] = {}
        for position, lane in enumerate(lanes_to_load):
            source = selected_sources[lane]
            track = _find_track(tracks, source)
            if track is None:
                message = tr(
                    "TID {tid} ({lane}) was not found in this episode.",
                    tid=source.get("tid") or "?",
                    lane=lane.upper(),
                )
                if lane == "es":
                    return None, message, {}
                warnings.append(message)
                cues[lane] = []
                continue
            if not track.get("is_text", True):
                message = tr(
                    "Track TID {tid} is image-based (PGS/VobSub), not text.",
                    tid=track.get("id"),
                )
                if lane == "es":
                    return None, message, {}
                warnings.append(message)
                cues[lane] = []
                continue

            def on_pct(pct: int, _lane: str = lane, _pos: int = position) -> None:
                overall = int((_pos + max(0, min(100, pct)) / 100.0) * 100)
                progress_cb("extract", _lane, overall / total_lanes)

            lane_cues, load_error, load_warn, dest = self._load_track_cues(
                video_path, track, fast, ttl_days, on_pct
            )
            if load_warn:
                warnings.append(f"{lane.upper()}: {load_warn}")
            if load_error:
                if lane == "es":
                    return None, load_error, {}
                warnings.append(f"{lane.upper()}: {load_error}")
                cues[lane] = []
                continue
            cues[lane] = lane_cues
            if dest:
                track_paths[lane] = dest
        for lane in LANES:
            cues.setdefault(lane, [])
        result_fallback = False
        result_fallback_reason = ""
        if not cues.get("result"):
            result_fallback = True
            result_fallback_reason = (
                "error" if selection.get("result") else "no_source"
            )
            cues["result"] = cues["es"]
        progress_cb("group", "", 100)
        grouped = group_lanes(cues)
        return (
            {
                "idx": idx,
                "short": ep_label(idx, video_path),
                "video": os.path.basename(video_path),
                "rows": grouped["rows"],
                "stats": grouped["stats"],
                "warnings": warnings,
                "result_fallback": result_fallback,
                "result_fallback_reason": result_fallback_reason,
            },
            None,
            track_paths,
        )

    def _cache_dest(self, video_path: str, track: dict) -> str:
        stat = os.stat(video_path)
        codec = str(track.get("codec_id") or "")
        key = "|".join(
            [
                os.path.abspath(video_path),
                str(stat.st_size),
                str(stat.st_mtime_ns),
                str(track.get("id")),
                codec,
            ]
        )
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()
        return os.path.join(CACHE_DIR, digest + ext_for_codec(codec))

    def _cache_valid(self, dest: str, ttl_days: int) -> bool:
        try:
            return (
                os.path.isfile(dest)
                and (time.time() - os.path.getmtime(dest)) < ttl_days * 86400
            )
        except OSError:
            return False

    def _load_track_cues(
        self,
        video_path: str,
        track: dict,
        fast: bool,
        ttl_days: int,
        on_pct: Callable[[int], None],
    ) -> tuple[list | None, str | None, str | None, str | None]:
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            dest = self._cache_dest(video_path, track)
        except OSError as exc:
            return None, tr("Could not prepare cache: {error}", error=exc), None, None
        tmp = f"{dest}.{os.getpid()}.{threading.get_ident()}.part"
        with self._extract_lock:
            warning = None
            if not self._cache_valid(dest, ttl_days):
                self._remove_file(dest)
                if fast:
                    try:
                        number = int(track.get("number") or 0)
                        if not number:
                            raise FastReadError(tr("track without a valid number"))
                        _ext, text = fast_extract(
                            video_path, number, on_pct=on_pct
                        )
                        with open(tmp, "w", encoding="utf-8") as out_file:
                            out_file.write(text)
                        os.replace(tmp, dest)
                    except FastReadError as exc:
                        warning = tr(
                            "Fast reader failed ({error}); used mkvextract",
                            error=exc,
                        )
                        _cache_log.warning(
                            "Fast reader failed for %s: %s",
                            os.path.basename(video_path),
                            exc,
                        )
                        self._remove_file(tmp)
                    except Exception as exc:  # noqa: BLE001 - fallback to mkvextract
                        warning = tr(
                            "Fast reader failed ({error}); used mkvextract",
                            error=exc,
                        )
                        _cache_log.warning(
                            "Fast reader failed for %s",
                            os.path.basename(video_path),
                            exc_info=True,
                        )
                        self._remove_file(tmp)
                if not self._cache_valid(dest, ttl_days):
                    extract_error = extract_track_progress(
                        video_path, track.get("id"), tmp, on_pct=on_pct
                    )
                    if extract_error:
                        self._remove_file(tmp)
                        return None, extract_error, warning, None
                    try:
                        os.replace(tmp, dest)
                    except OSError as exc:
                        self._remove_file(tmp)
                        return (
                            None,
                            tr("Could not save cache: {error}", error=exc),
                            warning,
                            None,
                        )

            try:
                cues = parse_sub_file(dest)
            except Exception as exc:  # noqa: BLE001 - corrupt cache -> error
                _cache_log.warning("Could not parse cached track %s", dest, exc_info=True)
                self._remove_file(dest)
                return (
                    None,
                    tr("Could not read extracted track: {error}", error=exc),
                    warning,
                    None,
                )
            if not cues:
                self._remove_file(dest)
                return (
                    None,
                    tr("The extracted track has no dialogue lines."),
                    warning,
                    None,
                )
            return cues, None, warning, dest

    @staticmethod
    def _remove_file(path: str) -> None:
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            _cache_log.warning("Could not remove %s", path, exc_info=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="cr-subfix 4-lane viewer")
    parser.add_argument("--session", dest="session", required=True)
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable WebView2 developer tools (also via CRSUBFIX_DEBUG=1)",
    )
    args = parser.parse_args()
    debug = bool(args.debug) or os.environ.get(
        "CRSUBFIX_DEBUG", ""
    ).strip().lower() in ("1", "true", "yes", "on")

    if webview is None:
        print(tr("Missing pywebview: pip install pywebview"), file=sys.stderr)
        raise SystemExit(2)
    try:
        data = load_session_file(args.session)
    except (OSError, ValueError, TypeError) as exc:
        print(tr("Could not read session: {error}", error=exc), file=sys.stderr)
        raise SystemExit(2) from exc

    set_language(data.get("lang"))
    tool_dir = data.get("tool_dir") or ""
    if tool_dir and os.path.isdir(tool_dir) and not os.environ.get("MKVTOOLNIX_PATH"):
        os.environ["MKVTOOLNIX_PATH"] = tool_dir
    options = data.get("options", {})
    try:
        ttl_days = max(1, int(options.get("cacheTtl", CACHE_TTL_DAYS)))
    except (TypeError, ValueError):
        ttl_days = CACHE_TTL_DAYS
    try:
        cleanup_cache(ttl_days)
    except Exception:  # noqa: BLE001 - cache cleanup is best effort
        _cache_log.warning("Cache cleanup skipped", exc_info=True)

    api = Api()
    try:
        api._correct_cache.cleanup()
        cleanup_outputs()
    except Exception:  # noqa: BLE001 - cache/output cleanup is best effort
        _cache_log.warning("cr-subfix output cleanup skipped", exc_info=True)
    api.load_session(
        data["videos"], data["sources"], data["selection"], options
    )
    window = webview.create_window(
        tr("ES-ES subtitle fix (4 lanes)"),
        url=os.path.join(WEB_DIR, "index.html"),
        js_api=api,
        width=1460,
        height=920,
        min_size=(1024, 640),
    )
    api._window = window
    webview.start(debug=debug)


if __name__ == "__main__":
    main()
