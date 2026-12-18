"""Build session.json for the vendored comparator from GlobalSetting."""

import json
import logging
import tempfile
import time
import uuid
from pathlib import Path

from packages.Startup import GlobalFiles
from packages.Startup.I18n import get_language, tr
from packages.Startup.PreDefined import language_display_to_code
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SubtitleTab.Widgets.Compare.replace_store import (
    get_replace_for_row,
)

SESSIONS_DIRNAME = "CompareSessions"
SESSION_MAX_AGE_DAYS = 7
SESSION_KEEP_NEWEST = 20

COMPARE_CACHE_DIRNAME = "comparador_subs_cache"
COMPARE_CACHE_DEFAULT_TTL_DAYS = 7
COMPARE_CACHE_MAX_FILES = 1000  # fixed internal cap, not a user setting


def compare_cache_dir() -> Path:
    """Extractor cache dir (same tempfile location the comparator uses)."""
    return Path(tempfile.gettempdir()) / COMPARE_CACHE_DIRNAME


def cleanup_compare_cache(max_age_days: int | None = None) -> tuple[int, float]:
    """Delete stale comparator extractions. Called at app startup."""
    if max_age_days is None:
        max_age_days = COMPARE_CACHE_DEFAULT_TTL_DAYS
    cache = compare_cache_dir()
    if not cache.is_dir():
        return 0, 0.0
    n, freed = 0, 0
    entries: list[tuple[float, Path]] = []
    try:
        for f in cache.iterdir():
            try:
                if f.is_file():
                    entries.append((f.stat().st_mtime, f))
            except OSError:
                pass
    except OSError as e:
        logging.warning("Could not list compare cache: %s", e)
        return 0, 0.0
    now = time.time()
    for mtime, fp in entries:
        try:
            stale_days = 1 if fp.suffix == ".part" else max_age_days
            if now - mtime < stale_days * 86400:
                continue
            freed += fp.stat().st_size
            fp.unlink(missing_ok=True)
            n += 1
        except OSError:
            pass
    try:
        remaining = sorted(
            (m, p) for m, p in entries if p.is_file() and not p.name.endswith(".part")
        )
        for _, fp in remaining[:-COMPARE_CACHE_MAX_FILES]:
            try:
                freed += fp.stat().st_size
                fp.unlink(missing_ok=True)
                n += 1
            except OSError:
                pass
    except OSError as e:
        logging.warning("Could not cap compare cache: %s", e)
    return n, freed / 1048576


def _str_list(values) -> list[str]:
    if values is None:
        return []
    if isinstance(values, (str, bytes, Path)):
        raise TypeError("Expected a list of paths, got a single value.")
    return [str(v) for v in values]


def embedded_track_label(tid: str, language: str, name: str) -> str:
    label = f"TID {tid} [{language}]"
    if name and name != "[Old]":
        label += f' "{name}"'
    return label


def collect_embedded_tracks(videos: list[str] | None = None) -> list[dict]:
    """Union of internal subtitle tracks across loaded videos.

    Same TID with differing language/name across episodes is labelled
    [varies by episode]. When videos is given, non-MKV files are skipped
    because the comparator only extracts embedded tracks from MKV.
    """
    infos = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_INFO or []
    by_id: dict[str, set[tuple[str, str]]] = {}
    meta: dict[str, dict] = {}
    for index, tracks in enumerate(infos):
        if videos is not None:
            if index >= len(videos):
                break
            if not str(videos[index]).lower().endswith(".mkv"):
                continue
        for track in tracks or []:
            tid = str(getattr(track, "id", "") or "").strip()
            if not tid:
                continue
            language = str(getattr(track, "language", "") or "")
            name = str(getattr(track, "track_name", "") or "")
            by_id.setdefault(tid, set()).add((language, name))
            if tid not in meta:
                meta[tid] = {
                    "language_code": str(getattr(track, "language_code", "") or ""),
                    "track_name": name,
                }
    out: list[dict] = []
    for tid in sorted(by_id, key=lambda v: (0, int(v)) if v.isdigit() else (1, v)):
        variants = by_id[tid]
        if len(variants) == 1:
            language, name = next(iter(variants))
            label = embedded_track_label(tid, language, name)
        else:
            label = tr("TID {tid} [varies by episode]", tid=tid)
        out.append(
            {
                "id": f"int:{tid}",
                "tid": tid,
                "label": label,
                **meta[tid],
            }
        )
    return out


def _tab_sort_key(tab) -> tuple:
    try:
        return (0, int(tab))
    except (TypeError, ValueError):
        return (1, str(tab))


def subtitle_tab_number(tab_index) -> int | str:
    """Visible 1-based tab number matching the subtitle tab selector."""
    try:
        wanted = int(tab_index)
    except (TypeError, ValueError):
        return str(tab_index)
    keys: list[int] = []
    for raw in GlobalSetting.SUBTITLE_FILES_LIST:
        try:
            keys.append(int(raw))
        except (TypeError, ValueError):
            continue
    keys = sorted(set(keys))
    try:
        return keys.index(wanted) + 1
    except ValueError:
        return wanted + 1


def batch_label(tab_index, lang="") -> str:
    number = subtitle_tab_number(tab_index)
    if lang:
        return tr("Batch {number} [{lang}]", number=number, lang=lang)
    return tr("Batch {number}", number=number)


def collect_external_compare_sources() -> list[dict]:
    """External subtitle batches (one per tab with loaded files)."""
    out: list[dict] = []
    for tab_index in sorted(GlobalSetting.SUBTITLE_FILES_LIST.keys(), key=_tab_sort_key):
        files = _str_list(
            GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.get(tab_index, [])
        )
        if not files:
            continue
        try:
            tab_no: int | str = int(tab_index)
        except (TypeError, ValueError):
            tab_no = str(tab_index)
        lang = str(GlobalSetting.SUBTITLE_LANGUAGE.get(tab_index, "") or "")
        label = batch_label(tab_index, lang)
        out.append(
            {
                "id": f"ext:{tab_no}",
                "tab": str(tab_no),
                "label": label,
                "files": files,
            }
        )
    return out


def default_free_sources(
    tab_index: int | None,
    embedded: list[dict],
    externals: list[dict],
) -> tuple[str | None, str | None]:
    """Contextual initial A/B selection for free comparison.

    Viewer-only: never writes SUBTITLE_COMPARE_INTERNAL_TID.
    """
    embedded_ids = [e["id"] for e in embedded]
    external_ids = [e["id"] for e in externals]
    all_ids = embedded_ids + external_ids
    if len(all_ids) < 2:
        return (all_ids[0] if all_ids else None), None
    pref_a = None
    pref_b = None
    if tab_index is not None:
        tid = GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID.get(tab_index)
        if tid is not None and f"int:{tid}" in embedded_ids:
            pref_a = f"int:{tid}"
        if f"ext:{tab_index}" in external_ids:
            pref_b = f"ext:{tab_index}"
    a = pref_a or all_ids[0]
    b = pref_b if pref_b and pref_b != a else None
    if b is None:
        b = next((item for item in external_ids if item != a), None)
    if b is None:
        b = next((item for item in all_ids if item != a), None)
    return a, b


def build_free_compare_session(
    tab_index: int | None = None,
) -> tuple[dict | None, str | None]:
    """Build the free-comparison payload (loaded sources only)."""
    videos = _str_list(GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST)
    if not videos:
        return None, tr("No videos loaded.")
    embedded = collect_embedded_tracks(videos)
    externals = collect_external_compare_sources()
    if len(embedded) + len(externals) < 2:
        return (
            None,
            tr(
                "Free comparison needs at least two loaded sources "
                "(embedded tracks or external batches)."
            ),
        )
    source_a, source_b = default_free_sources(tab_index, embedded, externals)
    if not source_a or not source_b or source_a == source_b:
        return None, tr("There are no two different sources to compare.")
    return (
        {
            "mode": "free",
            "lang": get_language(),
            "videos": videos,
            "embedded": embedded,
            "externals": externals,
            "selection": {"a": source_a, "b": source_b},
            "tool_dir": str(GlobalFiles.ToolsFolderPath.resolve()),
            "options": _compare_options_from_settings(),
        },
        None,
    )


def collect_compare_batches(
    only_tab: int | None = None,
) -> tuple[list[dict], list[str]]:
    """Return (batches, warnings). Only batches with TID + files."""
    batches: list[dict] = []
    warnings: list[str] = []
    videos = _str_list(GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST)
    if not videos:
        return [], [tr("No videos loaded in the Videos tab.")]
    if only_tab is not None:
        tab_ids = [only_tab]
    else:
        tab_ids = list(GlobalSetting.SUBTITLE_FILES_LIST.keys())
    for tab_index in tab_ids:
        externals = _str_list(
            GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.get(tab_index, [])
        )
        if not externals:
            continue
        tid = GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID.get(tab_index)
        if tid is None:
            continue
        try:
            tid_int = int(tid)
        except (TypeError, ValueError) as e:
            raise ValueError(
                tr("Batch {tab}: invalid internal TID ({error}).", tab=tab_index, error=e)
            )
        lang = GlobalSetting.SUBTITLE_LANGUAGE.get(tab_index, "")
        label = batch_label(tab_index, lang)
        marks = []
        replace_meta = {}
        pair_count = min(len(videos), len(externals))
        for idx in range(pair_count):
            entry = get_replace_for_row(videos[idx], tab_index)
            if entry is None:
                continue
            if str(entry.get("old_tid")) != str(tid_int):
                continue
            marks.append(idx)
            language_display = str(entry.get("language") or "")
            language_code = language_display_to_code(
                language_display, fallback_raw=language_display
            )
            replace_meta[str(idx)] = {
                "video": str(entry.get("video") or videos[idx]),
                "external": str(entry.get("external") or externals[idx]),
                "old_tid": str(entry.get("old_tid") or ""),
                "language_code": str(language_code),
                "language_legacy": str(language_code),
                "track_name": str(entry.get("track_name") or ""),
                "default": bool(entry.get("default", False)),
                "forced": bool(entry.get("forced", False)),
            }
        batches.append(
            {
                "key": str(tab_index),
                "label": label,
                "lang": str(lang),
                "videos": videos,
                "externals": externals,
                "internal_ref": {
                    "id": tid_int,
                    "tool_dir": str(GlobalFiles.ToolsFolderPath.resolve()),
                },
                "replace": marks,
                "replace_meta": replace_meta,
            }
        )
    if not batches:
        warnings.append(tr("No batch has internal track + files to compare."))
    return batches, warnings


def _compare_options_from_settings() -> dict:
    """Seed session.json options from persisted defaults (Options.py)."""
    try:
        from packages.Startup.Options import Options

        return {
            "fmt": bool(Options.Compare_Ignore_Format),
            "ws": bool(Options.Compare_Ignore_Whitespace),
            "num": bool(Options.Compare_Ignore_Numbering),
            "tol": int(Options.Compare_Tolerance_Ms),
            "fast": bool(Options.Compare_Fast_Extract),
            "showCodes": bool(Options.Compare_Show_Codes),
            "cacheTtl": int(Options.Compare_Cache_Max_Age_Days),
            "pairSlots": bool(Options.Compare_Pair_Identical_Slots),
        }
    except Exception:
        return {
            "fmt": True,
            "ws": False,
            "num": True,
            "tol": 500,
            "fast": True,
            "showCodes": False,
            "cacheTtl": 7,
            "pairSlots": False,
        }


def _sessions_root() -> Path:
    return GlobalFiles.AppDataFolderPath.resolve() / SESSIONS_DIRNAME


def prune_compare_sessions() -> None:
    """Best-effort cleanup of old session dirs (bounded growth)."""
    root = _sessions_root()
    try:
        dirs = sorted(
            (d for d in root.iterdir() if d.is_dir()),
            key=lambda d: d.stat().st_mtime,
        )
    except OSError as e:
        logging.warning("Could not list compare sessions: %s", e)
        return
    now = time.time()
    victims = []
    for i, d in enumerate(dirs):
        try:
            too_old = (now - d.stat().st_mtime) / 86400 > SESSION_MAX_AGE_DAYS
        except OSError:
            continue
        if too_old or (len(dirs) - i) > SESSION_KEEP_NEWEST:
            victims.append(d)
    for d in victims:
        try:
            for f in d.iterdir():
                try:
                    f.unlink()
                except OSError as e:
                    logging.warning("Could not delete %s: %s", f, e)
            try:
                d.rmdir()
            except OSError as e:
                logging.warning("Could not remove %s: %s", d, e)
        except OSError as e:
            logging.warning("Could not prune %s: %s", d, e)


def write_compare_session(
    batches: list[dict], dest_dir: Path | None = None
) -> tuple[Path, Path]:
    """Write session.json and reserve result.json. Return (session, result)."""
    base = dest_dir or (_sessions_root() / f"{int(time.time())}_{uuid.uuid4().hex[:8]}")
    base.mkdir(exist_ok=True, parents=True)
    session_path = base / "session.json"
    result_path = base / "result.json"
    payload = {
        "batches": batches,
        "options": _compare_options_from_settings(),
        "lang": get_language(),
    }
    with open(session_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    prune_compare_sessions()
    return session_path, result_path


def write_free_compare_session(payload: dict, dest_dir: Path | None = None) -> Path:
    """Write a free-comparison session.json (no result.json reserved)."""
    data = dict(payload)
    if "mode" not in data:
        data["mode"] = "free"
    if "options" not in data:
        data["options"] = _compare_options_from_settings()
    data.setdefault("lang", get_language())
    base = dest_dir or (_sessions_root() / f"{int(time.time())}_{uuid.uuid4().hex[:8]}")
    base.mkdir(exist_ok=True, parents=True)
    session_path = base / "session.json"
    with open(session_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    prune_compare_sessions()
    return session_path


def read_compare_session_options(session_path) -> dict:
    """Read the options key back from session.json (best-effort)."""
    try:
        with open(session_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    opts = (data or {}).get("options", {})
    return dict(opts) if isinstance(opts, dict) else {}


def read_compare_result(
    result_path: Path,
) -> tuple[list[dict], list, str | None]:
    """Read result.json. Return (decisions, scope tabs, error).

    Missing file = cancelled (review-only close). An existing file with
    no decisions = the user explicitly applied an empty selection.
    """
    try:
        if not result_path.exists():
            return [], [], tr("Comparator closed without applying (no result.json).")
        with open(result_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return [], [], tr("Could not read result file: {error}", error=e)
    decisions = data.get("decisions", [])
    if not isinstance(decisions, list):
        return [], [], tr("result.json has unexpected format.")
    tabs = data.get("tabs", [])
    if not isinstance(tabs, list):
        tabs = []
    return decisions, tabs, None
