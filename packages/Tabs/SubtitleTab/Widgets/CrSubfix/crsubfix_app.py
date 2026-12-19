"""Read-only 4-lane ES-ES subtitle review window (pywebview, offline).

Preloaded only: the muxer writes session.json (videos, embedded sources,
selection) and opens this viewer with --session. No API calls and no file
modifications are performed here; the 4th lane is a preview source.
"""

import argparse
import hashlib
import json
import logging
import os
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


from lanes import LANES, group_lanes
from mkv_sparse import FastReadError, fast_extract
from mkv_tools import extract_track_progress, list_sub_tracks
from subs import parse_sub_file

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


def _settings_path() -> str:
    app_data = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(app_data, "MKV Muxing Batch GUI", "CrSubfixSettings.json")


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
        return 0, 0.0
    for name in names:
        file_path = os.path.join(CACHE_DIR, name)
        try:
            if not os.path.isfile(file_path):
                continue
            entries.append((os.path.getmtime(file_path), file_path))
        except OSError:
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
            continue
    try:
        remaining.sort()
        for _, file_path in remaining[: max(0, len(remaining) - CACHE_MAX_FILES)]:
            try:
                freed += os.path.getsize(file_path)
                os.remove(file_path)
                n += 1
            except OSError:
                continue
    except OSError:
        pass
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
            self._version = 0
            self._items = [self._blank_item() for _ in self._videos]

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
            return {
                "episodes": [
                    {"idx": i, "label": ep_label(i, path)}
                    for i, path in enumerate(self._videos)
                ],
                "sources": list(self._sources),
                "selection": dict(self._selection),
                "settings": dict(self._view_settings),
            }

    def ui_save_settings(self, settings: dict) -> dict:
        saved = save_view_settings(settings)
        with self._lock:
            self._view_settings = saved
        return {"ok": True, "settings": dict(saved)}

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
                return {"status": "ready", "episode": item["result"]}
            return {"status": "idle"}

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

        try:
            result, error = self._compute_episode(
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
        with self._lock:
            if version != self._version or idx >= len(self._items):
                return
            item = self._items[idx]
            if item["version"] != version or item.get("gen") != generation:
                return
            item["loading"] = False
            item["error"] = error
            item["result"] = result

    def _compute_episode(
        self,
        idx: int,
        video_path: str,
        selection: dict,
        sources_by_id: dict,
        fast: bool,
        ttl_days: int,
        progress_cb: Callable[[str, str, int], None],
    ) -> tuple[dict | None, str | None]:
        if not os.path.isfile(video_path):
            return None, tr("Video file not found: {path}", path=video_path)
        progress_cb("tracks", "", -1)
        tracks, error = list_sub_tracks(video_path)
        if error:
            return None, error
        if not tracks:
            return None, tr("The MKV has no subtitle tracks")
        selected_sources = {
            lane: sources_by_id.get(selection.get(lane) or "")
            for lane in LANES
            if selection.get(lane)
        }
        if "es" not in selected_sources or selected_sources["es"] is None:
            return None, tr("Select an ES-ES source track.")
        lanes_to_load = [lane for lane in LANES if lane in selected_sources]
        total_lanes = max(1, len(lanes_to_load))
        cues = {}
        warnings: list[str] = []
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
                    return None, message
                warnings.append(message)
                cues[lane] = []
                continue
            if not track.get("is_text", True):
                message = tr(
                    "Track TID {tid} is image-based (PGS/VobSub), not text.",
                    tid=track.get("id"),
                )
                if lane == "es":
                    return None, message
                warnings.append(message)
                cues[lane] = []
                continue

            def on_pct(pct: int, _lane: str = lane, _pos: int = position) -> None:
                overall = int((_pos + max(0, min(100, pct)) / 100.0) * 100)
                progress_cb("extract", _lane, overall / total_lanes)

            lane_cues, load_error, load_warn = self._load_track_cues(
                video_path, track, fast, ttl_days, on_pct
            )
            if load_warn:
                warnings.append(f"{lane.upper()}: {load_warn}")
            if load_error:
                if lane == "es":
                    return None, load_error
                warnings.append(f"{lane.upper()}: {load_error}")
                cues[lane] = []
                continue
            cues[lane] = lane_cues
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
    ) -> tuple[list | None, str | None, str | None]:
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            dest = self._cache_dest(video_path, track)
        except OSError as exc:
            return None, tr("Could not prepare cache: {error}", error=exc), None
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
                        return None, extract_error, warning
                    try:
                        os.replace(tmp, dest)
                    except OSError as exc:
                        self._remove_file(tmp)
                        return (
                            None,
                            tr("Could not save cache: {error}", error=exc),
                            warning,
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
                )
            if not cues:
                self._remove_file(dest)
                return None, tr("The extracted track has no dialogue lines."), warning
            return cues, None, warning

    @staticmethod
    def _remove_file(path: str) -> None:
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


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
