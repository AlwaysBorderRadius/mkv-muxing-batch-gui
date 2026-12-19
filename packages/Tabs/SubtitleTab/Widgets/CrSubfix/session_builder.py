"""Build session.json for the cr-subfix 4-lane window from GlobalSetting."""

import json
import logging
import time
import uuid
from pathlib import Path

from packages.Startup import GlobalFiles
from packages.Startup.I18n import get_language, tr
from packages.Startup.PreDefined import canonical_language_code
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SubtitleTab.Widgets.Compare.session_builder import (
    embedded_track_label,
)
from packages.Tabs.SubtitleTab.Widgets.CrSubfix.history import (
    DEFAULT_HISTORY_MAX_AGE_DAYS,
    MAX_HISTORY_MAX_AGE_DAYS,
)

_log = logging.getLogger(__name__)

SESSIONS_DIRNAME = "CrSubfixSessions"
SESSION_MAX_AGE_DAYS = 7
SESSION_KEEP_NEWEST = 20

_IMAGE_CODEC_HINTS = ("pgs", "vobsub", "dvd", "dvb", "hdmv", "xsub")


def _is_text_codec(codec: str) -> bool:
    text = str(codec or "").lower()
    return not any(hint in text for hint in _IMAGE_CODEC_HINTS)


def _tid_sort_key(tid: str) -> tuple[int, int | str]:
    try:
        return (0, int(tid))
    except (TypeError, ValueError):
        return (1, str(tid))


def collect_embedded_subtitle_sources() -> list[dict]:
    """Union of embedded text subtitle tracks across the loaded MKV videos."""
    infos = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_INFO or []
    all_videos = [str(path) for path in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST]
    variants: dict[str, set[tuple[str, str, str, str]]] = {}
    first_meta: dict[str, dict] = {}
    for index, tracks in enumerate(infos):
        if index >= len(all_videos):
            break
        if not all_videos[index].lower().endswith(".mkv"):
            continue
        for track in tracks or []:
            tid = str(getattr(track, "id", "") or "").strip()
            if not tid:
                continue
            codec = str(getattr(track, "codec", "") or "")
            if not _is_text_codec(codec):
                continue
            language = str(getattr(track, "language", "") or "")
            language_code = str(getattr(track, "language_code", "") or "")
            track_name = str(getattr(track, "track_name", "") or "")
            variants.setdefault(tid, set()).add(
                (language, language_code, track_name, codec)
            )
            if tid not in first_meta:
                first_meta[tid] = {
                    "language": language,
                    "language_code": language_code,
                    "track_name": track_name,
                    "codec": codec,
                }
    out: list[dict] = []
    for tid in sorted(variants, key=_tid_sort_key):
        meta = dict(first_meta[tid])
        if len(variants[tid]) == 1:
            label = embedded_track_label(tid, meta["language"], meta["track_name"])
        else:
            label = tr("TID {tid} [varies by episode]", tid=tid)
            languages = {item[0] for item in variants[tid]}
            codes = {item[1] for item in variants[tid]}
            names = {item[2] for item in variants[tid]}
            if len(languages) > 1:
                meta["language"] = ""
            if len(codes) > 1:
                meta["language_code"] = ""
            if len(names) > 1:
                meta["track_name"] = ""
        out.append(
            {
                "id": f"int:{tid}",
                "tid": tid,
                "label": label,
                "language_code": meta["language_code"],
                "language": meta["language"],
                "track_name": meta["track_name"],
                "codec": meta["codec"],
            }
        )
    return out


def _norm(value: object) -> str:
    return str(value or "").strip().lower()


def _name_hints(source: dict) -> str:
    return f"{_norm(source.get('track_name'))} {_norm(source.get('language'))}"


def _is_latam(source: dict) -> bool:
    code = canonical_language_code(source.get("language_code") or "")
    hints = _name_hints(source)
    return code in ("es-419", "spa-419") or any(
        hint in hints
        for hint in (
            "latino",
            "latam",
            "latin america",
            "spanish (la)",
            "español (latinoamérica)",
            "espanol (latinoamerica)",
        )
    )


def _is_spain(source: dict) -> bool:
    if _is_latam(source):
        return False
    code = canonical_language_code(source.get("language_code") or "")
    hints = _name_hints(source)
    return (
        code in ("spa", "es", "es-es", "spa-es")
        or "español" in hints
        or "espanol" in hints
        or "spanish (spain)" in hints
        or "castellano" in hints
    )


def _is_english(source: dict) -> bool:
    code = canonical_language_code(source.get("language_code") or "")
    hints = _name_hints(source)
    return (
        code in ("eng", "en")
        or code.startswith("en-")
        or "english" in hints
        or "inglés" in hints
        or "ingles" in hints
    )


def _source_score(source: dict, lane: str) -> int | None:
    if lane == "lat":
        if not _is_latam(source):
            return None
    elif lane == "es":
        if not _is_spain(source):
            return None
    elif lane == "en":
        if not _is_english(source):
            return None
    else:
        return None
    name = _norm(source.get("track_name"))
    score = 0
    if "crunchy" in name:
        score += 100
    for hint in ("karaoke", "fansub", "legacy", "kashikoi", "kuro"):
        if hint in name:
            score -= 80
    codec_compact = "".join(ch for ch in _norm(source.get("codec")) if ch.isalnum())
    if "substationalpha" in codec_compact or "ass" in codec_compact:
        score += 5
    return score


def auto_select_sources(sources: list[dict]) -> dict[str, str]:
    """Pick default EN/LAT/ES/Result sources, preferring Crunchyroll text tracks."""
    selection = {"en": "", "lat": "", "es": "", "result": ""}
    for lane in ("en", "lat", "es"):
        scored = []
        for source in sources:
            score = _source_score(source, lane)
            if score is None:
                continue
            scored.append((score, _tid_sort_key(source.get("tid", "")), source["id"]))
        if scored:
            scored.sort(key=lambda item: (-item[0], item[1]))
            selection[lane] = scored[0][2]
    return selection


def _session_options() -> dict:
    try:
        from packages.Startup.Options import Options

        return {
            "fast": bool(Options.Compare_Fast_Extract),
            "cacheTtl": int(Options.Compare_Cache_Max_Age_Days),
            "historyMaxAgeDays": max(
                1,
                min(
                    MAX_HISTORY_MAX_AGE_DAYS,
                    int(Options.CrSubfix_History_Max_Age_Days),
                ),
            ),
        }
    except (ImportError, AttributeError, TypeError, ValueError):
        return {
            "fast": True,
            "cacheTtl": 7,
            "historyMaxAgeDays": DEFAULT_HISTORY_MAX_AGE_DAYS,
        }


def build_crsubfix_session(
    tab_index: int | None = None,
) -> tuple[dict | None, str | None]:
    """Build the 4-lane session payload for loaded MKV videos."""
    del tab_index  # session covers every loaded MKV; kept for future batch modes
    videos = [
        str(path)
        for path in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST
        if str(path).lower().endswith(".mkv")
    ]
    if not videos:
        return (
            None,
            tr("Fix ES-ES needs loaded MKV videos with embedded subtitles."),
        )
    sources = collect_embedded_subtitle_sources()
    if not sources:
        return (
            None,
            tr("No text subtitle tracks were found embedded in the loaded videos."),
        )
    return (
        {
            "mode": "crsubfix",
            "lang": get_language(),
            "videos": videos,
            "sources": sources,
            "selection": auto_select_sources(sources),
            "tool_dir": str(GlobalFiles.ToolsFolderPath.resolve()),
            "options": _session_options(),
        },
        None,
    )


def _sessions_root() -> Path:
    return GlobalFiles.AppDataFolderPath.resolve() / SESSIONS_DIRNAME


def prune_crsubfix_sessions() -> None:
    """Best-effort cleanup of old cr-subfix session dirs."""
    root = _sessions_root()
    try:
        dirs = sorted(
            (d for d in root.iterdir() if d.is_dir()),
            key=lambda d: d.stat().st_mtime,
        )
    except OSError as e:
        _log.warning("Could not list cr-subfix sessions: %s", e)
        return
    now = time.time()
    victims = []
    for i, folder in enumerate(dirs):
        try:
            too_old = (now - folder.stat().st_mtime) / 86400 > SESSION_MAX_AGE_DAYS
        except OSError:
            continue
        if too_old or (len(dirs) - i) > SESSION_KEEP_NEWEST:
            victims.append(folder)
    for folder in victims:
        try:
            for file_path in folder.iterdir():
                try:
                    file_path.unlink()
                except OSError as e:
                    _log.warning("Could not delete %s: %s", file_path, e)
            try:
                folder.rmdir()
            except OSError as e:
                _log.warning("Could not remove %s: %s", folder, e)
        except OSError as e:
            _log.warning("Could not prune %s: %s", folder, e)


def write_crsubfix_session(payload: dict, dest_dir: Path | None = None) -> Path:
    """Write session.json under AppData and prune old sessions."""
    base = dest_dir or (_sessions_root() / f"{int(time.time())}_{uuid.uuid4().hex[:8]}")
    base.mkdir(exist_ok=True, parents=True)
    session_path = base / "session.json"
    data = dict(payload)
    if "mode" not in data:
        data["mode"] = "crsubfix"
    if "lang" not in data:
        data["lang"] = get_language()
    if "options" not in data:
        data["options"] = _session_options()
    with open(session_path, "w", encoding="utf-8") as session_file:
        json.dump(data, session_file, ensure_ascii=False, indent=2)
    prune_crsubfix_sessions()
    return session_path
