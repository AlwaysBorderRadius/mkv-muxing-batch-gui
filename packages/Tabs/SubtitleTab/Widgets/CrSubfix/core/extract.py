"""Track extraction/cache helpers for the cr-subfix CLI (reuses Compare/engine)."""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import time
from collections.abc import Callable

from mkv_sparse import FastReadError, fast_extract
from mkv_tools import extract_track_progress, list_sub_tracks
from subs import parse_sub_file

_log = logging.getLogger(__name__)

CACHE_DIR = os.path.join(tempfile.gettempdir(), "crsubfix_subs_cache")
CACHE_TTL_DAYS = 7


def ext_for_codec(codec_id: str) -> str:
    codec = (codec_id or "").upper()
    return ".ass" if ("ASS" in codec or "SSA" in codec) else ".srt"


def cache_dest(video_path: str, track: dict) -> str:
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


def source_key_for(video_path: str, tracks: dict[str, dict | None]) -> str:
    parts = [os.path.abspath(video_path)]
    try:
        stat = os.stat(video_path)
        parts.extend([str(stat.st_size), str(stat.st_mtime_ns)])
    except OSError:
        parts.append("missing-stat")
    for lane in ("es", "en", "lat"):
        track = tracks.get(lane) or {}
        parts.append(
            f"{lane}:{track.get('id', '')}:{track.get('codec_id', '')}:"
            f"{track.get('name', '')}:{track.get('language', '')}"
        )
    return "|".join(parts)


def find_track(tracks: list[dict], tid: str) -> dict | None:
    wanted = str(tid).strip()
    for track in tracks or []:
        if str(track.get("id")) == wanted:
            return track
    return None


def _norm_lang(value: object) -> str:
    return str(value or "").strip().lower().replace("_", "-")


def _is_latam_code(code: str) -> bool:
    if not code:
        return False
    if code in ("es-419", "spa-419"):
        return True
    if code.startswith(("es-", "spa-")):
        region = code.split("-", 1)[1]
        return region not in ("es", "spa")
    return False


def _track_latam(track: dict) -> bool:
    name = _norm_lang(track.get("name"))
    ietf = _norm_lang(track.get("language_ietf"))
    lang = _norm_lang(track.get("language"))
    if any(
        hint in name
        for hint in (
            "latino",
            "latam",
            "latin america",
            "spanish (la)",
            "español (latinoamérica)",
            "espanol (latinoamerica)",
        )
    ):
        return True
    return _is_latam_code(ietf) or _is_latam_code(lang)


def _track_spain(track: dict) -> bool:
    if _track_latam(track):
        return False
    name = _norm_lang(track.get("name"))
    ietf = _norm_lang(track.get("language_ietf"))
    lang = _norm_lang(track.get("language"))
    if ietf in ("es", "es-es", "spa", "spa-es"):
        return True
    if lang in ("es", "es-es", "spa", "spa-es"):
        return True
    return any(
        hint in name
        for hint in ("español", "espanol", "castellano", "spanish (spain)")
    )


def _track_english(track: dict) -> bool:
    name = _norm_lang(track.get("name"))
    ietf = _norm_lang(track.get("language_ietf"))
    lang = _norm_lang(track.get("language"))
    if lang == "eng" or ietf == "en" or ietf.startswith("en-"):
        return True
    return any(hint in name for hint in ("english", "inglés", "ingles"))


def _tid_sort_key(tid: str) -> tuple[int, int | str]:
    try:
        return (0, int(tid))
    except (TypeError, ValueError):
        return (1, str(tid))


def detect_tracks(tracks: list[dict]) -> dict[str, str]:
    """Best-effort EN/LAT/ES-ES TID pick for folder batches (Crunchyroll first)."""

    def score(track: dict, lane: str) -> int | None:
        name = str(track.get("name") or "").lower()
        if not track.get("is_text", True):
            return None
        if lane == "lat":
            if not _track_latam(track):
                return None
        elif lane == "es":
            if not _track_spain(track):
                return None
        elif lane == "en":
            if not _track_english(track):
                return None
        else:
            return None
        points = 0
        if "crunchy" in name:
            points += 100
        for hint in ("karaoke", "fansub", "legacy", "kashikoi", "kuro", "one"):
            if hint in name:
                points -= 80
        if "honorific" in name:
            points -= 90
        if lane == "es" and "español" in name and "karaoke" not in name:
            points += 10
        if lane == "lat" and "latino" in name and "karaoke" not in name:
            points += 10
        return points

    out: dict[str, str] = {}
    for lane in ("en", "lat", "es"):
        scored = []
        for track in tracks or []:
            points = score(track, lane)
            if points is None:
                continue
            tid = str(track.get("id"))
            scored.append((points, _tid_sort_key(tid), tid))
        if scored:
            scored.sort(key=lambda item: (-item[0], item[1]))
            out[lane] = scored[0][2]
    return out


def load_track_cues(
    video_path: str,
    track: dict,
    *,
    fast: bool = True,
    ttl_days: int = CACHE_TTL_DAYS,
    on_pct: Callable[[int], None] | None = None,
) -> tuple[list | None, str | None, str | None, str | None]:
    """Return (cues, extracted_path, error, warning)."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        dest = cache_dest(video_path, track)
    except OSError as exc:
        return None, None, f"Could not prepare cache: {exc}", None
    warning = None
    fresh = False
    try:
        fresh = os.path.isfile(dest) and (
            time.time() - os.path.getmtime(dest)
        ) < ttl_days * 86400
    except OSError:
        fresh = False
    if not fresh:
        tmp = f"{dest}.{os.getpid()}.part"
        if fast:
            try:
                number = int(track.get("number") or 0)
                if not number:
                    raise FastReadError("track without a valid number")
                _ext, text = fast_extract(
                    video_path,
                    number,
                    on_pct=on_pct,
                )
                with open(tmp, "w", encoding="utf-8") as out_file:
                    out_file.write(text)
                os.replace(tmp, dest)
                fresh = True
            except Exception as exc:  # noqa: BLE001 - fallback to mkvextract
                warning = f"Fast reader failed ({exc}); used mkvextract"
                _log.warning(
                    "Fast reader failed for %s: %s",
                    os.path.basename(video_path),
                    exc,
                )
                try:
                    if os.path.isfile(tmp):
                        os.remove(tmp)
                except OSError:
                    _log.warning("Could not remove %s", tmp, exc_info=True)
        if not fresh:
            try:
                if os.path.isfile(dest):
                    os.remove(dest)
            except OSError:
                _log.warning("Could not remove stale %s", dest, exc_info=True)
            if not os.path.isdir(CACHE_DIR):
                os.makedirs(CACHE_DIR, exist_ok=True)
            extract_error = extract_track_progress(
                video_path, track.get("id"), tmp, on_pct=on_pct
            )
            if extract_error:
                try:
                    if os.path.isfile(tmp):
                        os.remove(tmp)
                except OSError:
                    _log.warning("Could not remove %s", tmp, exc_info=True)
                return None, None, extract_error, warning
            try:
                os.replace(tmp, dest)
            except OSError as exc:
                return None, None, f"Could not save cache: {exc}", warning
    try:
        cues = parse_sub_file(dest)
    except Exception as exc:  # noqa: BLE001 - corrupt extraction
        _log.warning("Could not parse cached track %s", dest, exc_info=True)
        return None, None, f"Could not read extracted track: {exc}", warning
    if not cues:
        return None, None, "The extracted track has no dialogue lines.", warning
    return cues, dest, None, warning


def list_tracks(video_path: str) -> tuple[list[dict] | None, str | None]:
    return list_sub_tracks(video_path)


def cleanup_extract_cache(
    ttl_days: int = CACHE_TTL_DAYS, max_files: int = 1000
) -> None:
    """Best-effort pruning of extracted subtitle cache files."""
    if not os.path.isdir(CACHE_DIR):
        return
    now = time.time()
    entries: list[tuple[float, str]] = []
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        _log.warning("Could not list extract cache", exc_info=True)
        return
    for name in names:
        path = os.path.join(CACHE_DIR, name)
        try:
            if not os.path.isfile(path):
                continue
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if now - mtime >= ttl_days * 86400:
            try:
                os.remove(path)
            except OSError:
                _log.warning("Could not remove stale extract cache %s", path)
            continue
        entries.append((mtime, path))
    entries.sort()
    for _, path in entries[: max(0, len(entries) - max_files)]:
        try:
            os.remove(path)
        except OSError:
            _log.warning("Could not prune extract cache %s", path)
