"""Batch subtitle comparator (vendored) — pywebview UI + local engine.

Preloaded only: the Qt app writes session.json (batches + options) and
reads result.json. The web UI is viewer-only (no file management);
it starts empty and the user picks episodes or bulk-compares.
The process exits(2) without --session.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import threading
import time

if "__file__" in globals():
    _FILE_DIR = os.path.dirname(os.path.abspath(__file__))
else:
    _FILE_DIR = os.getcwd()
if getattr(sys, "frozen", False):
    # Frozen second executable: bundled assets may live next to the exe or
    # under the packages tree copied by setup.py.
    _EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    _FROZEN_PKG_DIR = os.path.join(
        _EXE_DIR, "packages", "Tabs", "SubtitleTab", "Widgets", "Compare"
    )
    _HERE = _EXE_DIR
    for _candidate in (
        _EXE_DIR,
        _FROZEN_PKG_DIR,
        os.path.join(
            _EXE_DIR, "lib", "packages", "Tabs", "SubtitleTab", "Widgets", "Compare"
        ),
    ):
        if os.path.isdir(os.path.join(_candidate, "web")):
            _HERE = _candidate
            break
else:
    _HERE = _FILE_DIR
_ENGINE = os.path.join(_HERE, "engine")
if _ENGINE not in sys.path:
    sys.path.insert(0, _ENGINE)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import webview
except ImportError:
    webview = None

try:
    from packages.Startup.I18n import catalog_snapshot, set_language, tr
except ImportError:
    _SOURCE_ROOT = os.path.abspath(os.path.join(_HERE, "..", "..", "..", "..", ".."))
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


import compar
from compar import Options

try:
    from packages.Tabs.SubtitleTab.Widgets.Compare.engine.mkv_sparse import (
        FastReadError,
        fast_extract,
    )
    from packages.Tabs.SubtitleTab.Widgets.Compare.engine.mkv_tools import (
        extract_track_progress,
        find_exe,
        list_sub_tracks,
        resolve_tid,
        track_label,
    )
    from packages.Tabs.SubtitleTab.Widgets.Compare.engine.subs import (
        format_ms,
        parse_sub_file,
    )
except ImportError:
    from mkv_sparse import FastReadError, fast_extract
    from mkv_tools import (
        extract_track_progress,
        find_exe,
        list_sub_tracks,
        resolve_tid,
        track_label,
    )
    from subs import format_ms, parse_sub_file

BASE_DIR = _HERE
WEB_DIR = os.path.join(BASE_DIR, "web")

SUB_EXTS = (".ass", ".ssa", ".srt", ".vtt")

CACHE_DIR = os.path.join(tempfile.gettempdir(), "comparador_subs_cache")
CACHE_TTL_DAYS = 7
CACHE_MAX_FILES = 1000


def cleanup_cache(max_age_days=None):
    """Drop stale extractions and cap the total. Return (removed, mb)."""
    if max_age_days is None:
        max_age_days = CACHE_TTL_DAYS
    if not os.path.isdir(CACHE_DIR):
        return 0, 0.0
    n, freed = 0, 0
    entries = []
    for f in os.listdir(CACHE_DIR):
        fp = os.path.join(CACHE_DIR, f)
        try:
            if not os.path.isfile(fp):
                continue
            entries.append((os.path.getmtime(fp), fp))
        except OSError:
            pass
    now = time.time()
    for mtime, fp in entries:
        try:
            stale_days = 1 if fp.endswith(".part") else max_age_days
            if now - mtime < stale_days * 86400:
                continue
            freed += os.path.getsize(fp)
            os.remove(fp)
            n += 1
        except OSError:
            pass
    try:
        remaining = sorted(
            (m, p) for m, p in entries if os.path.isfile(p) and not p.endswith(".part")
        )
        for _, fp in remaining[:-CACHE_MAX_FILES]:
            try:
                freed += os.path.getsize(fp)
                os.remove(fp)
                n += 1
            except OSError:
                pass
    except OSError:
        pass
    return n, freed / 1048576


def ext_for_codec(codec_id):
    codec = (codec_id or "").upper()
    return ".ass" if ("ASS" in codec or "SSA" in codec) else ".srt"


def is_mkv(path):
    return os.path.splitext(path)[1].lower() == ".mkv"


def is_sub(path):
    return os.path.splitext(path)[1].lower() in SUB_EXTS


def _drop_cache_file(dest):
    try:
        if os.path.isfile(dest):
            os.remove(dest)
    except OSError:
        pass


def _load_free_session_file(data):
    """Read and sanitize a free-comparison session.json (raise TypeError)."""
    raw_videos = data.get("videos", [])
    if not isinstance(raw_videos, list):
        raise TypeError("session.json: 'videos' must be a list.")
    videos = [str(p) for p in raw_videos]
    raw_embedded = data.get("embedded", [])
    if not isinstance(raw_embedded, list):
        raise TypeError("session.json: 'embedded' must be a list.")
    embedded = []
    for item in raw_embedded:
        if not isinstance(item, dict):
            continue
        tid = str(item.get("tid") or "").strip()
        if not tid:
            continue
        source_id = str(item.get("id") or f"int:{tid}")
        embedded.append(
            {
                "id": source_id,
                "tid": tid,
                "label": str(item.get("label") or f"TID {tid}"),
                "language_code": str(item.get("language_code") or ""),
                "track_name": str(item.get("track_name") or ""),
            }
        )
    raw_externals = data.get("externals", [])
    if not isinstance(raw_externals, list):
        raise TypeError("session.json: 'externals' must be a list.")
    externals = []
    for item in raw_externals:
        if not isinstance(item, dict):
            continue
        tab = item.get("tab")
        tab_s = str(tab if tab is not None else "").strip()
        if not tab_s:
            continue
        files_raw = item.get("files", [])
        if not isinstance(files_raw, list):
            raise TypeError("session.json: external 'files' must be a list.")
        files = [str(p) for p in files_raw]
        if not files:
            continue
        externals.append(
            {
                "id": str(item.get("id") or f"ext:{tab_s}"),
                "tab": tab_s,
                "label": str(item.get("label") or tr("Batch {number}", number=tab_s)),
                "files": files,
            }
        )
    raw_selection = data.get("selection", {})
    selection = raw_selection if isinstance(raw_selection, dict) else {}
    options = data.get("options", {})
    if not isinstance(options, dict):
        options = {}
    return {
        "mode": "free",
        "videos": videos,
        "embedded": embedded,
        "externals": externals,
        "selection": {
            "a": str(selection.get("a") or ""),
            "b": str(selection.get("b") or ""),
        },
        "tool_dir": str(data.get("tool_dir") or ""),
        "lang": str(data.get("lang") or "en"),
        "options": options,
    }


def load_session_file(path):
    """Read GUI session.json with schema checks (raise TypeError)."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise TypeError("session.json: root must be an object.")
    mode = str(data.get("mode") or "replace")
    if mode == "free":
        return _load_free_session_file(data)
    if mode != "replace":
        raise TypeError(f"session.json: unknown mode '{mode}'.")
    raw_batches = data.get("batches", [])
    if not isinstance(raw_batches, list):
        raise TypeError("session.json: 'batches' must be a list.")
    out = []
    for b in raw_batches:
        if not isinstance(b, dict):
            raise TypeError("session.json: each batch must be an object.")
        videos = b.get("videos", [])
        externals = b.get("externals", [])
        if not isinstance(videos, list) or not isinstance(externals, list):
            raise TypeError("session.json: 'videos'/'externals' must be lists.")
        ref = b.get("internal_ref") or {}
        if not isinstance(ref, dict):
            raise TypeError("session.json: 'internal_ref' must be an object.")
        replace_raw = b.get("replace", [])
        replace_marks = []
        if isinstance(replace_raw, list):
            for item in replace_raw:
                if isinstance(item, bool):
                    continue
                try:
                    idx = int(item)
                except (TypeError, ValueError):
                    continue
                if idx >= 0:
                    replace_marks.append(idx)
        raw_meta = b.get("replace_meta", {})
        replace_meta = {}
        if isinstance(raw_meta, dict):
            for raw_idx, item in raw_meta.items():
                try:
                    idx = int(raw_idx)
                except (TypeError, ValueError):
                    continue
                if idx < 0 or not isinstance(item, dict):
                    continue
                replace_meta[str(idx)] = {
                    "video": str(item.get("video") or ""),
                    "external": str(item.get("external") or ""),
                    "old_tid": str(item.get("old_tid") or ""),
                    "language_code": str(item.get("language_code") or ""),
                    "language_legacy": str(item.get("language_legacy") or ""),
                    "track_name": str(item.get("track_name") or ""),
                    "default": bool(item.get("default", False)),
                    "forced": bool(item.get("forced", False)),
                }
        out.append(
            {
                "key": str(b.get("key", b.get("label", "?"))),
                "label": str(b.get("label", "?")),
                "lang": str(b.get("lang", "")),
                "videos": [str(p) for p in videos],
                "externals": [str(p) for p in externals],
                "internal_ref": ref,
                "replace": replace_marks,
                "replace_meta": replace_meta,
            }
        )
    options = data.get("options", {})
    if not isinstance(options, dict):
        options = {}
    return {
        "batches": out,
        "options": options,
        "lang": str(data.get("lang") or "en"),
    }


class EpisodeResult:
    def __init__(self, short, pairs=None, stats=None, error=None, warn=None):
        self.short = short
        self.pairs = pairs or []
        self.stats = stats or {}
        self.error = error
        self.warn = warn
        self.tid = None
        self.track = None
        self.show_codes = False
        self.src_a = None
        self.src_b = None


def pair_to_dict(p, show_codes=False):
    def side(cue, num, moved, tokens):
        if cue is None:
            return None
        rng = f"{format_ms(cue.start)} --> {format_ms(cue.end)}"
        return {"num": num, "hdr": rng, "tokens": tokens, "moved": bool(moved)}

    def num(which):
        n = getattr(p, which, None)
        if n is not None:
            return n
        idx = p.a_idx if which == "a_num" else p.b_idx
        return (idx + 1) if idx is not None else 0

    def text(cue):
        return cue.raw if show_codes else cue.plain

    if p.kind == "modified" and p.a is not None and p.b is not None:
        ta, tb = compar.diff_token_sides(text(p.a), text(p.b))
    else:
        ta = [[text(p.a), False]] if p.a else None
        tb = [[text(p.b), False]] if p.b else None
    delta = None
    if p.time_diff:
        start_delta = compar.delta_str(p.d_start)
        end_delta = compar.delta_str(p.d_end)
        if p.d_start == p.d_end:
            delta = f"[\u0394 {start_delta}]"
        else:
            delta = f"[\u0394 {start_delta} / {end_delta}]"
    return {
        "kind": p.kind,
        "a": side(p.a, num("a_num"), getattr(p, "a_moved", False), ta),
        "b": side(p.b, num("b_num"), getattr(p, "b_moved", False), tb),
        "tdiff": p.time_diff,
        "delta": delta,
    }


def ep_label(idx, video_path, max_len=80):
    """Chapter label for lists and titles (video side only)."""
    name = os.path.basename(video_path or "") or "…"
    if len(name) > max_len:
        name = name[: max_len - 1] + "…"
    return f"{idx + 1:02d} · {name}"


def ep_to_dict(r):
    d = {"short": r.short, "error": r.error, "warn": r.warn}
    if getattr(r, "src_a", None):
        d["srcA"] = r.src_a
    if getattr(r, "src_b", None):
        d["srcB"] = r.src_b
    if r.tid is not None:
        d["tid"] = r.tid
    if r.track:
        d["track"] = {
            "id": r.track.get("id"),
            "language": r.track.get("language") or "",
            "name": r.track.get("name") or "",
            "codec": r.track.get("codec") or "",
            "codec_id": r.track.get("codec_id") or "",
            "default": bool(r.track.get("default")),
            "forced": bool(r.track.get("forced")),
        }
    if not r.error:
        d["summary"] = compar.summary_line(r.stats)
        d["equalCount"] = r.stats.get("equal", 0)
        d["total"] = r.stats.get("total", 0)
        d["diffCount"] = r.stats.get("diff", 0)
        show = bool(getattr(r, "show_codes", False))
        d["pairs"] = [pair_to_dict(p, show) for p in r.pairs]
    return d


class Api:
    def __init__(self):
        self._window = None
        self._session = None
        self._lock = threading.Lock()
        self._extract_sema = threading.Semaphore(4)
        # Multi-batch: key -> {label, lang, videos, externals, track...}.
        self._batches: dict[str, dict] = {}
        self._active_key: str | None = None
        self._batch_order: list[str] = []
        self._result_path = None
        self._session_path = None
        self._default_opts: dict = {}
        self._mode = "replace"
        # Free comparison catalog (loaded sources only).
        self._free_batch_key = "free"
        self._free_videos: list[str] = []
        self._free_embedded: dict[str, dict] = {}
        self._free_externals: dict[str, dict] = {}
        self._free_order: list[str] = []
        self._free_selection: dict = {"a": None, "b": None}
        self._free_track_cache: dict[tuple, list] = {}
        self._free_select_seq = -1

    def _set_default_options(self, options) -> None:
        self._default_opts = dict(options or {})
        try:
            self._cache_ttl_days = max(1, int(self._default_opts.get("cacheTtl", 7)))
        except (TypeError, ValueError):
            self._cache_ttl_days = CACHE_TTL_DAYS

    def load_free_session(self, data, result_path=None, options=None, session_path=None):
        """Preload a free-comparison catalog (no session/compare yet)."""
        self._mode = "free"
        self._result_path = result_path
        self._session_path = session_path
        self._set_default_options(options)
        self._free_videos = [str(p) for p in data.get("videos", [])]
        self._free_embedded = {}
        self._free_externals = {}
        self._free_order = []
        for item in data.get("embedded", []) or []:
            source_id = str(item.get("id") or "")
            if source_id and source_id not in self._free_embedded:
                self._free_embedded[source_id] = dict(item)
                self._free_order.append(source_id)
        for item in data.get("externals", []) or []:
            source_id = str(item.get("id") or "")
            if (
                source_id
                and source_id not in self._free_embedded
                and source_id not in self._free_externals
            ):
                self._free_externals[source_id] = dict(item)
                self._free_order.append(source_id)
        selection = data.get("selection") or {}
        source_a = str(selection.get("a") or "")
        source_b = str(selection.get("b") or "")
        if not self._free_valid_selection(source_a, source_b):
            source_a, source_b = self._default_free_selection()
        self._free_selection = {"a": source_a, "b": source_b}
        self._free_track_cache = {}
        self._free_select_seq = -1
        self._batches = {}
        self._batch_order = []
        self._active_key = self._free_batch_key
        self._rebuild_free_batch()
        return {
            "sources": self._free_public_catalog(),
            "selection": dict(self._free_selection),
        }

    def _free_valid_selection(self, source_a, source_b) -> bool:
        if not source_a or not source_b or source_a == source_b:
            return False
        known = set(self._free_embedded) | set(self._free_externals)
        return source_a in known and source_b in known

    def _default_free_selection(self) -> tuple[str | None, str | None]:
        ids = list(self._free_order)
        if len(ids) < 2:
            return (ids[0] if ids else None), None
        return ids[0], ids[1]

    def _free_public_catalog(self) -> list[dict]:
        out = []
        for source_id in self._free_order:
            if source_id in self._free_embedded:
                item = self._free_embedded[source_id]
                out.append(
                    {
                        "id": source_id,
                        "kind": "internal",
                        "label": item.get("label") or source_id,
                        "count": len(self._free_videos),
                    }
                )
            else:
                item = self._free_externals[source_id]
                files = item.get("files") or []
                out.append(
                    {
                        "id": source_id,
                        "kind": "external",
                        "label": item.get("label") or source_id,
                        "count": min(len(self._free_videos), len(files)),
                    }
                )
        return out

    def _free_side_for_id(self, source_id):
        if source_id in self._free_embedded:
            item = self._free_embedded[source_id]
            return {
                "id": source_id,
                "kind": "internal",
                "tid": str(item.get("tid") or ""),
                "language_code": item.get("language_code") or "",
                "track_name": item.get("track_name") or "",
                "label": item.get("label") or source_id,
            }
        item = self._free_externals.get(source_id)
        if item is not None:
            return {
                "id": source_id,
                "kind": "external",
                "tab": item.get("tab") or "",
                "files": list(item.get("files") or []),
                "label": item.get("label") or source_id,
            }
        return None

    @staticmethod
    def _free_track_cache_key(video):
        """Cache key for list_sub_tracks: (path, mtime, size)."""
        try:
            st = os.stat(video)
            return (str(video), st.st_mtime_ns, st.st_size)
        except OSError:
            return (str(video), None, None)

    @staticmethod
    def _free_synthetic_track(side):
        tid = str((side or {}).get("tid") or "")
        numeric_id = int(tid) if tid.isdigit() else tid
        return {
            "id": numeric_id,
            "language": (side or {}).get("language_code") or "",
            "name": (side or {}).get("track_name") or "",
            "codec": "",
            "codec_id": "",
            "number": None,
            "default": False,
            "forced": False,
            "is_text": True,
        }

    def _free_find_track(self, tid, catalog_item):
        """Resolve an embedded TID against the loaded MKVs (once per video).

        Runs in compare workers (never under self._lock) so startup and
        source selection do not launch mkvmerge -J synchronously.
        """
        for video in self._free_videos:
            if not is_mkv(video):
                continue
            cache_key = self._free_track_cache_key(video)
            with self._lock:
                cached = self._free_track_cache.get(cache_key)
            if cached is None:
                try:
                    subs, err = list_sub_tracks(video)
                except OSError:
                    subs, err = None, "error"
                if err or subs is None:
                    continue
                cached = subs
                with self._lock:
                    self._free_track_cache[cache_key] = cached
            for track in cached:
                if str(track.get("id")) == str(tid):
                    return track
        return self._free_synthetic_track(catalog_item)

    def _free_side_paths(self, side: dict) -> list[str]:
        if side["kind"] == "internal":
            return list(self._free_videos)
        return list(side.get("files") or [])[: len(self._free_videos)]

    def _build_free_batch(self, side_a, side_b):
        paths_a = self._free_side_paths(side_a)
        paths_b = self._free_side_paths(side_b)
        count = min(len(paths_a), len(paths_b))
        if count <= 0:
            return None
        return {
            "label": tr("Free comparison"),
            "lang": "",
            "paths_a": paths_a[:count],
            "paths_b": paths_b[:count],
            "episode_paths": list(self._free_videos[:count]),
            "chosen_track": None,
            "chosen_tid": None,
            "session": None,
            "initial_replace": {},
            "initial_replace_meta": {},
            "free_side_a": side_a,
            "free_side_b": side_b,
        }

    def _prepare_free_batch(self, source_a, source_b):
        """Resolve source descriptors (no subprocesses, no lock needed)."""
        if source_a == source_b:
            return None
        side_a = self._free_side_for_id(source_a)
        side_b = self._free_side_for_id(source_b)
        if side_a is None or side_b is None:
            return None
        return self._build_free_batch(side_a, side_b)

    def _apply_free_batch_locked(self, entry) -> None:
        self._batches = {}
        self._batch_order = []
        self._active_key = self._free_batch_key
        self._session = None
        if entry is not None:
            self._batches[self._free_batch_key] = entry
            self._batch_order = [self._free_batch_key]

    def _rebuild_free_batch(self) -> None:
        entry = self._prepare_free_batch(
            self._free_selection.get("a"), self._free_selection.get("b")
        )
        self._apply_free_batch_locked(entry)

    def ui_free_select(self, source_a, source_b, seq=None):
        if self._mode != "free":
            return {"error": tr("Only available in free comparison.")}
        source_a = str(source_a or "")
        source_b = str(source_b or "")
        if not self._free_valid_selection(source_a, source_b):
            return {"error": tr("Choose two different sources.")}
        try:
            seq_val = int(seq) if seq is not None else None
        except (TypeError, ValueError):
            seq_val = None
        with self._lock:
            stale = seq_val is not None and seq_val < self._free_select_seq
            if not stale and seq_val is not None:
                self._free_select_seq = seq_val
        if stale:
            return self.ui_state()
        # Source descriptors are cheap; resolve side tracks later in workers.
        entry = self._prepare_free_batch(source_a, source_b)
        if entry is None:
            return {"error": tr("No pairs for these sources.")}
        with self._lock:
            if seq_val is None or seq_val == self._free_select_seq:
                self._free_selection = {"a": source_a, "b": source_b}
                self._apply_free_batch_locked(entry)
        return self.ui_state()

    # -- multi-batch session -------------------------------------------
    def _resolve_batch_track(self, b: dict) -> None:
        """Resolve the muxer-chosen TID against the first MKV (once)."""
        if b.get("chosen_track") is not None:
            return
        wanted = b.get("chosen_tid")
        if wanted is None:
            return
        try:
            wanted_id = int(wanted)
        except (TypeError, ValueError):
            return
        mkv = next((p for p in b.get("paths_a", []) if is_mkv(p)), None)
        if not mkv:
            return
        try:
            subs, err = list_sub_tracks(mkv)
        except Exception:
            return
        if err or not subs:
            return
        for t in subs:
            if t["id"] == wanted_id:
                b["chosen_track"] = t
                return

    def load_batches(self, batches, result_path=None, options=None, session_path=None):
        """Preload batches from session.json. No compare starts here."""
        self._mode = "replace"
        self._result_path = result_path
        self._session_path = session_path
        self._set_default_options(options)
        self._batches = {}
        self._batch_order = []
        for b in batches:
            key = str(b["key"])
            paths_a = list(b.get("videos", []))
            paths_b = list(b.get("externals", []))
            pair_count = min(len(paths_a), len(paths_b))
            initial_replace = {}
            for raw_idx in b.get("replace", []) or []:
                try:
                    idx = int(raw_idx)
                except (TypeError, ValueError):
                    continue
                if 0 <= idx < pair_count:
                    initial_replace[idx] = True
            initial_replace_meta = {}
            raw_meta = b.get("replace_meta", {})
            if isinstance(raw_meta, dict):
                for raw_idx, item in raw_meta.items():
                    try:
                        idx = int(raw_idx)
                    except (TypeError, ValueError):
                        continue
                    if idx in initial_replace and isinstance(item, dict):
                        initial_replace_meta[idx] = dict(item)
            entry = {
                "label": b["label"],
                "lang": b.get("lang", ""),
                "paths_a": paths_a,
                "paths_b": paths_b,
                "chosen_track": None,
                "chosen_tid": (b.get("internal_ref") or {}).get("id"),
                "session": None,
                "initial_replace": initial_replace,
                "initial_replace_meta": initial_replace_meta,
            }
            self._resolve_batch_track(entry)
            self._batches[key] = entry
            self._batch_order.append(key)
        if self._batch_order:
            self._active_key = self._batch_order[0]
            self._session = None
        return {"batches": self.ui_batches()}

    def ui_batches(self):
        if self._mode == "free":
            return []
        out = []
        for key in self._batch_order:
            b = self._batches[key]
            out.append(
                {
                    "key": key,
                    "label": b["label"],
                    "lang": b.get("lang", ""),
                    "countA": len(b.get("paths_a", [])),
                    "countB": len(b.get("paths_b", [])),
                    "active": key == self._active_key,
                    "begun": b.get("session") is not None,
                }
            )
        return out

    def _stash_active(self):
        if self._active_key and self._active_key in self._batches:
            self._batches[self._active_key]["session"] = self._session

    def ui_select_batch(self, key):
        key = str(key)
        if key not in self._batches:
            return {"error": tr("Unknown batch: {key}", key=key)}
        with self._lock:
            self._stash_active()
            self._active_key = key
            self._session = self._batches[key].get("session")
        st = self.ui_state()
        st["batches"] = self.ui_batches()
        return st

    # -- state (direct viewer, no file-management screen) ------------------
    def _tools_warn(self):
        mm = find_exe("mkvmerge.exe")
        me = find_exe("mkvextract.exe")
        if not mm:
            return tr("mkvmerge not found — install MKVToolNix")
        if not me:
            return tr("mkvmerge ok, but mkvextract missing (install MKVToolNix)")
        return ""

    def _active_batch(self):
        if self._active_key and self._active_key in self._batches:
            return self._batches[self._active_key]
        return None

    def ui_state(self):
        b = self._active_batch()
        track = (b or {}).get("chosen_track")
        pairs = (
            self._shorts(self._batch_pairs(b), (b or {}).get("episode_paths"))
            if b
            else []
        )
        state = {
            "toolsWarn": self._tools_warn(),
            "mode": self._mode,
            "batches": self.ui_batches(),
            "activeBatch": self._active_key,
            "trackLabel": track_label(track) if track else "",
            "hasTrack": track is not None,
            "begun": (b or {}).get("session") is not None,
            "pairs": pairs,
        }
        if self._mode == "free":
            state["hasTrack"] = bool(pairs)
            state["freeSources"] = self._free_public_catalog()
            state["freeSelection"] = dict(self._free_selection)
        return state

    def ui_overview(self):
        """Per-episode status/marks for the active batch (dropdown labels)."""
        with self._lock:
            b = self._active_batch()
            key = self._active_key
            if b is None:
                return {"key": key, "marked": 0, "episodes": []}
            s = b.get("session")
            pairs = list(s.get("pairs", [])) if s is not None else self._batch_pairs(b)
            if s is not None:
                marks = s.get("replace", {}) or {}
                cache = s.get("cache", {}) or {}
            else:
                marks = b.get("initial_replace", {}) or {}
                cache = {}
            episodes = []
            marked = 0
            for idx in range(len(pairs)):
                replace = bool(marks.get(idx, False))
                if replace:
                    marked += 1
                res = cache.get(idx)
                if res is None:
                    status = "pending"
                    diff = 0
                elif res.error:
                    status = "error"
                    diff = 0
                else:
                    status = "ready"
                    diff = res.stats.get("diff", 0) or 0
                episodes.append(
                    {
                        "idx": idx,
                        "replace": replace,
                        "status": status,
                        "diff": diff,
                    }
                )
        return {"key": key, "marked": marked, "episodes": episodes}

    def ui_i18n(self):
        """Return active language and catalog for the web viewer."""
        language, strings = catalog_snapshot()
        return {"lang": language, "strings": strings}

    def ui_get_options(self):
        with self._lock:
            d = dict(self._default_opts or {})
        d.setdefault("fmt", True)
        d.setdefault("ws", False)
        d.setdefault("num", True)
        d.setdefault("tol", 500)
        d.setdefault("fast", True)
        d.setdefault("showCodes", False)
        d.setdefault("pairSlots", False)
        return d

    @staticmethod
    def _canon_opts(opts, base=None):
        """Viewer option keys in canonical form (tolerant, never errors).

        Invalid tol falls back to 500 here; the launcher write-back keeps
        the current value instead — both benign, the viewer sanitizes first.
        """
        b = dict(base or {})
        o = opts or {}
        try:
            tol = max(0, int(o.get("tol", b.get("tol", 500))))
        except (TypeError, ValueError):
            tol = 500
        d = {
            "fmt": bool(o.get("fmt", b.get("fmt", True))),
            "ws": bool(o.get("ws", b.get("ws", False))),
            "num": bool(o.get("num", b.get("num", True))),
            "tol": tol,
            "fast": bool(o.get("fast", b.get("fast", True))),
            "showCodes": bool(o.get("showCodes", b.get("showCodes", False))),
            "pairSlots": bool(o.get("pairSlots", b.get("pairSlots", False))),
        }
        if "cacheTtl" in b:
            d["cacheTtl"] = b["cacheTtl"]
        return d

    def _persist_session_options(self, opts):
        """Best-effort rewrite of the options key in session.json.

        Gives the launcher a read-back channel for persisting the
        viewer's option defaults between app sessions. Never raises.
        """
        path = self._session_path
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return
            old = data.get("options", {})
            merged = dict(old) if isinstance(old, dict) else {}
            merged.update(opts)
            data["options"] = merged
            tmp = str(path) + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except (OSError, ValueError):
            pass

    def ui_set_options(self, opts):
        """Remember viewer option defaults (no re-compare side effects)."""
        with self._lock:
            self._default_opts = self._canon_opts(opts, self._default_opts)
            self._persist_session_options(self._default_opts)
        return {"ok": True}

    # -- compare session (starts empty, user launches it) -------
    def _batch_pairs(self, b):
        pairs = list(zip(b.get("paths_a", []), b.get("paths_b", [])))
        n = min(len(b.get("paths_a", [])), len(b.get("paths_b", [])))
        return pairs[:n]

    def _make_opt(self, opts):
        try:
            tol = max(0, int(opts.get("tol", 500) or 0))
        except (TypeError, ValueError):
            return None, {"error": tr("Invalid tolerance (must be a number)")}
        opt = Options(
            bool(opts.get("fmt", True)),
            bool(opts.get("ws", False)),
            bool(opts.get("num", True)),
            tol,
            show_codes=bool(opts.get("showCodes", False)),
            pair_identical_slots=bool(opts.get("pairSlots", False)),
        )
        return opt, None

    def _new_session(
        self,
        pairs,
        opt,
        opts,
        owner=None,
        track=None,
        mode="replace",
        chosen_a=None,
        chosen_b=None,
        episode_paths=None,
        free_side_a=None,
        free_side_b=None,
    ):
        return {
            "pairs": pairs,
            "opt": opt,
            "cache": {},
            "loading": set(),
            "bulk_running": False,
            "bulk_ready": [],
            "progress": {},
            "gen": {},
            "replace": {},
            "replace_meta": {},
            "fast": bool((opts or {}).get("fast", True)),
            "owner": owner if owner is not None else self._active_key,
            "track": (
                track
                if track is not None
                else (self._active_batch() or {}).get("chosen_track")
            ),
            "mode": mode,
            "chosen_a": chosen_a,
            "chosen_b": chosen_b,
            "episode_paths": (
                [str(p) for p in episode_paths[: len(pairs)]] if episode_paths else None
            ),
            "free_side_a": free_side_a,
            "free_side_b": free_side_b,
        }

    def _shorts(self, pairs, episode_paths=None):
        # Chapter labels (video side only); no state/summary here.
        paths = list(episode_paths) if episode_paths else None
        out = []
        for i, (pa, _pb) in enumerate(pairs):
            label_path = paths[i] if paths is not None and i < len(paths) else pa
            out.append(ep_label(i, label_path))
        return out

    @staticmethod
    def _side_chosen(session, side):
        s = session or {}
        if s.get("mode") == "free":
            chosen = s.get("chosen_a" if side == "a" else "chosen_b")
            if chosen is not None:
                return chosen
            side_info = s.get("free_side_a" if side == "a" else "free_side_b") or {}
            if side_info.get("kind") == "internal":
                return Api._free_synthetic_track(side_info)
            return None
        return s.get("track")

    def _free_session_kwargs(self, b: dict) -> dict:
        if self._mode != "free":
            return {}
        return {
            "mode": "free",
            "episode_paths": b.get("episode_paths"),
            "free_side_a": b.get("free_side_a"),
            "free_side_b": b.get("free_side_b"),
        }

    def ui_begin(self, opts):
        with self._lock:
            b = self._active_batch()
            if b is None:
                return {
                    "error": (
                        tr("No pairs for these sources.")
                        if self._mode == "free"
                        else tr("No active batch")
                    )
                }
            if not b.get("paths_a") or not b.get("paths_b"):
                return {
                    "error": (
                        tr("No pairs for these sources.")
                        if self._mode == "free"
                        else tr("This batch has no videos and external files.")
                    )
                }
            pairs = self._batch_pairs(b)
            if not pairs:
                return {"error": tr("No pairs in this batch.")}
            if self._mode == "replace" and any(
                is_mkv(pa) or is_mkv(pb) for pa, pb in pairs
            ):
                if b.get("chosen_track") is None:
                    return {"error": tr("This batch has no internal track selected.")}
            opt, err = self._make_opt(opts or {})
            if err:
                return err
            s = self._new_session(
                pairs,
                opt,
                opts or {},
                owner=self._active_key,
                track=b.get("chosen_track"),
                **self._free_session_kwargs(b),
            )
            if self._mode == "replace":
                # Keep user marks across re-compare (same file pairs); on the
                # first compare of this window seed from the marks saved by Qt.
                prev_session = b.get("session")
                if prev_session is not None:
                    s["replace"] = dict(prev_session.get("replace", {}))
                    s["replace_meta"] = dict(prev_session.get("replace_meta", {}) or {})
                else:
                    s["replace"] = dict(b.get("initial_replace", {}))
                    s["replace_meta"] = dict(b.get("initial_replace_meta", {}) or {})
            self._session = s
            b["session"] = s
            self._default_opts = self._canon_opts(opts, self._default_opts)
            self._persist_session_options(self._default_opts)
            return {"pairs": self._shorts(pairs, b.get("episode_paths"))}

    def ui_begin_all(self, opts):
        if self._mode == "free":
            result = self.ui_begin(opts)
            if result.get("error"):
                return result
            return {"batches": {self._free_batch_key: result.get("pairs", [])}}
        out = {}
        with self._lock:
            self._stash_active()
            for key in self._batch_order:
                b = self._batches[key]
                if not b.get("paths_a") or not b.get("paths_b"):
                    continue
                pairs = self._batch_pairs(b)
                if not pairs:
                    continue
                if any(is_mkv(pa) or is_mkv(pb) for pa, pb in pairs):
                    if b.get("chosen_track") is None:
                        continue
                opt, err = self._make_opt(opts or {})
                if err:
                    return err
                s = self._new_session(
                    pairs,
                    opt,
                    opts or {},
                    owner=key,
                    track=b.get("chosen_track"),
                )
                # Keep user marks across re-compare (same file pairs); on the
                # first compare of this window seed from the saved marks.
                prev_session = b.get("session")
                if prev_session is not None:
                    s["replace"] = dict(prev_session.get("replace", {}))
                    s["replace_meta"] = dict(prev_session.get("replace_meta", {}) or {})
                else:
                    s["replace"] = dict(b.get("initial_replace", {}))
                    s["replace_meta"] = dict(b.get("initial_replace_meta", {}) or {})
                b["session"] = s
                if key == self._active_key:
                    self._session = s
                out[key] = self._shorts(pairs, b.get("episode_paths"))
            if out:
                active_key = self._active_key
                if active_key and active_key not in out:
                    b_active = self._batches.get(active_key)
                    if b_active is not None:
                        b_active["session"] = None
                    self._session = None
            self._default_opts = self._canon_opts(opts, self._default_opts)
            self._persist_session_options(self._default_opts)
        if not out:
            return {"error": tr("No batch has a track + files.")}
        return {"batches": out}

    # -- on-demand loading (worker thread + polling from JS) ---------
    def _cache_dest(self, mkv_path, tid, track):
        st = os.stat(mkv_path)
        codec = (track.get("codec_id") or "") if track else ""
        key = "|".join(
            [
                os.path.abspath(mkv_path),
                str(st.st_size),
                str(st.st_mtime_ns),
                str(tid),
                codec,
            ]
        )
        name = hashlib.sha1(key.encode("utf-8")).hexdigest()
        return os.path.join(CACHE_DIR, name + ext_for_codec(codec))

    def _cache_valid(self, dest):
        try:
            ttl_days = getattr(self, "_cache_ttl_days", None) or CACHE_TTL_DAYS
            return os.path.isfile(dest) and (time.time() - os.path.getmtime(dest)) < (
                ttl_days * 86400
            )
        except OSError:
            return False

    def _load_cues(self, path, chosen=None, on_stage=None, use_fast=True):
        """Return (cues|None, error|None, warn|None, track|None)."""
        if is_mkv(path):
            if chosen is None:
                return None, tr("No internal track selected for this batch."), None, None
            tid, warn0, err, track = resolve_tid(path, chosen)
            if err:
                return None, err, None, None
            fb_warn = None
            try:
                os.makedirs(CACHE_DIR, exist_ok=True)
                dest = self._cache_dest(path, tid, track)
            except OSError as e:
                return (
                    None,
                    tr("Could not prepare the cache: {error}", error=e),
                    None,
                    None,
                )
            if self._cache_valid(dest):
                try:
                    os.utime(dest, None)
                except OSError:
                    pass
                if on_stage:
                    on_stage("cache", 100)
            else:
                if use_fast:
                    fb_text = None
                    try:
                        if on_stage:
                            on_stage("extract", 0)
                        num = int((track or {}).get("number") or 0)
                        if not num:
                            raise FastReadError(tr("track without a valid number"))
                        _ext, fb_text = fast_extract(
                            path,
                            num,
                            on_pct=(
                                lambda p, _f=on_stage: _f("extract", p) if _f else None
                            ),
                        )
                    except FastReadError as e:
                        print(
                            f"[rapido] {os.path.basename(path)}: {e}; usando mkvextract",
                            flush=True,
                        )
                        fb_warn = tr(
                            "Fast reader failed ({error}); using mkvextract", error=e
                        )
                    except Exception as e:
                        print(
                            f"[rapido] {os.path.basename(path)}: fallo inesperado ({e}); "
                            "usando mkvextract",
                            flush=True,
                        )
                        fb_warn = tr(
                            "Fast reader failed ({error}); using mkvextract", error=e
                        )
                    if fb_text is not None:
                        tmp = f"{dest}.{threading.get_ident()}.part"
                        try:
                            with open(tmp, "w", encoding="utf-8") as f:
                                f.write(fb_text)
                            os.replace(tmp, dest)
                        except OSError as e:
                            _drop_cache_file(tmp)
                            return (
                                None,
                                tr("Could not save to cache: {error}", error=e),
                                None,
                                None,
                            )
                if not self._cache_valid(dest):
                    if on_stage:
                        on_stage("extract", 0)

                    def _pct(p, _f=on_stage):
                        try:
                            _f("extract", p)
                        except Exception:
                            pass

                    tmp = f"{dest}.{threading.get_ident()}.part"
                    err = extract_track_progress(
                        path, tid, tmp, on_pct=_pct if on_stage else None
                    )
                    if err:
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
                        return None, err, None, None
                    try:
                        os.replace(tmp, dest)
                    except OSError as e:
                        return (
                            None,
                            tr("Could not save to cache: {error}", error=e),
                            None,
                            None,
                        )
                    fb_warn = None
            warn = "; ".join(w for w in (warn0, fb_warn) if w) or None
            try:
                if on_stage:
                    on_stage("parse", -1)
                cues = parse_sub_file(dest)
            except Exception as e:
                _drop_cache_file(dest)
                return (
                    None,
                    tr("Could not read the extracted track: {error}", error=e),
                    None,
                    None,
                )
            if not cues:
                _drop_cache_file(dest)
                return None, tr("The extracted track has no dialogue lines"), None, None
            return cues, None, warn, track
        try:
            if on_stage:
                on_stage("parse", -1)
            cues = parse_sub_file(path)
        except Exception as e:
            return None, tr("Could not read: {error}", error=e), None, None
        if not cues:
            return None, tr("No dialogue lines"), None, None
        return cues, None, None, None

    def _owns(self, s):
        owner = (s or {}).get("owner")
        if owner is None:
            return s is self._session
        b = self._batches.get(owner)
        return b is not None and b.get("session") is s

    @staticmethod
    def _src_label(path, track):
        """Source caption: internal TID label for MKV, basename otherwise."""
        if is_mkv(path) and track is not None:
            try:
                return track_label(track)
            except Exception:
                pass
        return os.path.basename(path)

    def _compute(self, s, idx):
        pa, pb = s["pairs"][idx]
        episode_paths = s.get("episode_paths") or []
        short = ep_label(idx, episode_paths[idx] if idx < len(episode_paths) else pa)

        def stage_a(stage, pct):
            with self._lock:
                s["progress"][idx] = {"stage": stage, "pct": pct}

        def stage_b(stage, pct):
            if stage == "extract" and pct is not None and pct >= 0:
                pct = 50 + pct // 2
            with self._lock:
                s["progress"][idx] = {"stage": stage, "pct": pct}

        try:
            use_fast = s.get("fast", True)
            free_mode = s.get("mode") == "free"
            if free_mode:
                side_a = s.get("free_side_a") or {}
                side_b = s.get("free_side_b") or {}
                chosen_a = None
                chosen_b = None
                if side_a.get("kind") == "internal":
                    chosen_a = self._free_find_track(str(side_a.get("tid") or ""), side_a)
                if side_b.get("kind") == "internal":
                    chosen_b = self._free_find_track(str(side_b.get("tid") or ""), side_b)
            else:
                chosen_a = self._side_chosen(s, "a")
                chosen_b = self._side_chosen(s, "b")
            if (not free_mode or chosen_a is not None) and not is_mkv(pa):
                res = EpisodeResult(
                    short,
                    error=tr("A: embedded track only available in MKV."),
                )
                res.src_a = os.path.basename(pa)
                res.src_b = self._src_label(pb, chosen_b)
                return res
            if free_mode and chosen_b is not None and not is_mkv(pb):
                res = EpisodeResult(
                    short,
                    error=tr("B: embedded track only available in MKV."),
                )
                res.src_a = self._src_label(pa, chosen_a)
                res.src_b = os.path.basename(pb)
                return res
            ca, ea, wa, ta = self._load_cues(
                pa, chosen=chosen_a, on_stage=stage_a, use_fast=use_fast
            )
            if ea is None:
                cb, eb, wb, tb = self._load_cues(
                    pb, chosen=chosen_b, on_stage=stage_b, use_fast=use_fast
                )
            else:
                cb, eb, wb, tb = None, None, None, None
            if ea:
                res = EpisodeResult(short, error=f"A: {ea}")
                res.src_a = self._src_label(pa, chosen_a)
                res.src_b = self._src_label(pb, chosen_b)
                return res
            if eb:
                res = EpisodeResult(short, error=f"B: {eb}")
                res.src_a = self._src_label(pa, ta if ta is not None else chosen_a)
                res.src_b = self._src_label(pb, chosen_b)
                return res
            warn = "; ".join(w for w in (wa, wb) if w) or None
            with self._lock:
                s["progress"][idx] = {"stage": "align", "pct": -1}
            aligned = compar.align(ca, cb, s["opt"])
            res = EpisodeResult(short, aligned, compar.stats(aligned), warn=warn)
            res.show_codes = bool(s["opt"].show_codes)
            # Resolved internal TID (.mkv side only): inherit props on replace.
            if is_mkv(pa) and ta:
                res.tid = ta.get("id")
                res.track = ta
            elif is_mkv(pb) and tb:
                res.tid = tb.get("id")
                res.track = tb
            res.src_a = self._src_label(pa, ta if ta is not None else chosen_a)
            res.src_b = self._src_label(pb, tb if tb is not None else chosen_b)
            return res
        except Exception as e:
            res = EpisodeResult(short, error=tr("Internal error: {error}", error=e))
            try:
                _pa, _pb = s["pairs"][idx]
                res.src_a = self._src_label(_pa, self._side_chosen(s, "a"))
                res.src_b = self._src_label(_pb, self._side_chosen(s, "b"))
            except Exception:
                pass
            return res
        finally:
            with self._lock:
                s["loading"].discard(idx)
                s["progress"].pop(idx, None)

    def _bg_load(self, s, idx, gen):
        with self._extract_sema:
            try:
                res = self._compute(s, idx)
            except Exception as e:
                try:
                    pa, pb = s["pairs"][idx]
                    episode_paths = s.get("episode_paths") or []
                    short = ep_label(
                        idx,
                        episode_paths[idx] if idx < len(episode_paths) else pa,
                    )
                    base_a, base_b = os.path.basename(pa), os.path.basename(pb)
                except Exception:
                    pa, pb, base_a, base_b = None, None, "", ""
                    short = ep_label(idx, "")
                res = EpisodeResult(short, error=tr("Internal error: {error}", error=e))
                res.src_a = (
                    self._src_label(pa, self._side_chosen(s, "a")) if pa else base_a
                )
                res.src_b = (
                    self._src_label(pb, self._side_chosen(s, "b")) if pb else base_b
                )
        with self._lock:
            if not self._owns(s):
                return
            if s["gen"].get(idx, 0) != gen:
                return
            s["cache"][idx] = res
            s["bulk_ready"].append(idx)

    def ui_request(self, idx, force=False):
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": tr("Invalid episode index")}
        s = self._session
        if not s:
            return {"error": tr("No session")}
        with self._lock:
            if idx < 0 or idx >= len(s.get("pairs", [])):
                return {"error": tr("Invalid episode index")}
            if not force and idx in s["cache"]:
                return {"status": "ready"}
            if idx in s["loading"]:
                return {"status": "pending"}
            if force:
                s["cache"].pop(idx, None)
                s["gen"][idx] = s["gen"].get(idx, 0) + 1
            s["loading"].add(idx)
            gen = s["gen"].get(idx, 0)
        threading.Thread(target=self._bg_load, args=(s, idx, gen), daemon=True).start()
        return {"status": "pending"}

    def ui_get(self, idx):
        s = self._session
        if not s:
            return {"status": "none"}
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"status": "none", "error": tr("Invalid index")}
        if idx < 0 or idx >= len(s.get("pairs", [])):
            return {"status": "none", "error": tr("Invalid index")}
        if idx in s["cache"]:
            d = ep_to_dict(s["cache"][idx])
            d["replace"] = bool(s.get("replace", {}).get(idx, False))
            return {"status": "ready", "ep": d}
        return {"status": "pending"}

    def ui_progress(self, idx):
        s = self._session
        if not s:
            return {"stage": None, "pct": -1}
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"stage": None, "pct": -1}
        with self._lock:
            return dict(s["progress"].get(idx, {"stage": None, "pct": -1}))

    def ui_all(self):
        s = self._session
        if not s:
            return {"error": tr("No session: click Compare batch first")}
        with self._lock:
            if s["bulk_running"]:
                return {"started": False}
            missing = [i for i in range(len(s["pairs"])) if i not in s["cache"]]
            if not missing:
                return {"started": False}
            s["bulk_running"] = True
            s["bulk_ready"] = []
        threading.Thread(target=self._bg_all, args=(s, missing), daemon=True).start()
        return {"started": True}

    def ui_all_batches(self):
        started = []
        with self._lock:
            targets = [
                (key, b.get("session"))
                for key, b in ((k, self._batches[k]) for k in self._batch_order)
                if b.get("session") is not None
            ]
            if not targets:
                return {"error": tr("No session: click Compare all first")}
            for key, s in targets:
                if s["bulk_running"]:
                    continue
                missing = [i for i in range(len(s["pairs"])) if i not in s["cache"]]
                if not missing:
                    continue
                s["bulk_running"] = True
                s["bulk_ready"] = []
                started.append((s, missing))
        for s, missing in started:
            threading.Thread(target=self._bg_all, args=(s, missing), daemon=True).start()
        return {"started": bool(started)}

    def _bg_all(self, s, missing):
        try:
            for idx in missing:
                with self._lock:
                    if not self._owns(s):
                        return
                    if idx in s["cache"] or idx in s["loading"]:
                        continue
                    s["loading"].add(idx)
                    gen = s["gen"].get(idx, 0)
                self._bg_load(s, idx, gen)
        finally:
            with self._lock:
                if self._owns(s):
                    s["bulk_running"] = False

    def ui_bulk(self):
        s = self._session
        if not s:
            return {"running": False, "done": 0, "total": 0, "ready": []}
        with self._lock:
            ready = list(s["bulk_ready"])
            s["bulk_ready"] = []
            done = len(s["cache"])
            running = s["bulk_running"]
            total = len(s["pairs"])
            loading = len(s["loading"])
        return {
            "running": running,
            "done": done,
            "total": total,
            "ready": ready,
            "loading": loading,
        }

    def ui_bulk_all(self):
        with self._lock:
            total_done, total_n, running, ready, loading = 0, 0, False, [], 0
            for key in self._batch_order:
                s = self._batches[key].get("session")
                if s is None:
                    continue
                total_done += len(s["cache"])
                total_n += len(s["pairs"])
                running = running or s["bulk_running"]
                loading += len(s["loading"])
            active = self._batches.get(self._active_key or "", {})
            s = (active or {}).get("session")
            if s is not None:
                ready = list(s["bulk_ready"])
                s["bulk_ready"] = []
        return {
            "running": running,
            "done": total_done,
            "total": total_n,
            "ready": ready,
            "loading": loading,
        }

    # -- replacement ------------------------------------------------------
    @staticmethod
    def _meta_from_result(pa, pb, res):
        if res is None or res.error:
            return None
        track = res.track or {}
        old_tid = res.tid if res.tid is not None else track.get("id")
        if old_tid is None or str(old_tid) == "":
            return None
        language_code = str(track.get("language_ietf") or track.get("language") or "")
        return {
            "video": pa if is_mkv(pa) else (pb if is_mkv(pb) else pa),
            "external": pb if is_sub(pb) else (pa if is_sub(pa) else pb),
            "old_tid": str(old_tid),
            "language_code": language_code,
            "language_legacy": str(track.get("language") or ""),
            "track_name": str(track.get("name") or ""),
            "default": bool(track.get("default")),
            "forced": bool(track.get("forced")),
        }

    def ui_set_replace(self, idx, replace):
        if self._mode != "replace":
            return {"error": tr("Not available in free comparison.")}
        s = self._session
        if not s:
            return {"error": tr("No session")}
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": tr("Invalid index")}
        with self._lock:
            if not replace:
                s.setdefault("replace", {}).pop(idx, None)
                s.setdefault("replace_meta", {}).pop(idx, None)
                return {"ok": True, "replace": False}
            pairs = s.get("pairs", [])
            if idx < 0 or idx >= len(pairs):
                return {"error": tr("Invalid index")}
            res = s.get("cache", {}).get(idx)
            if res is None or res.error:
                return {"error": tr("Episode not compared or failed")}
            if (res.stats.get("diff", 0) or 0) <= 0:
                return {"error": tr("No changes to replace")}
            s.setdefault("replace", {})[idx] = True
            pa, pb = pairs[idx]
            meta = self._meta_from_result(pa, pb, res)
            if meta is not None:
                s.setdefault("replace_meta", {})[idx] = meta
        return {"ok": True, "replace": True}

    def ui_replace_all(self, replace):
        if self._mode != "replace":
            return {"error": tr("Not available in free comparison.")}
        s = self._session
        if not s:
            return {"error": tr("No session")}
        with self._lock:
            rep = s.setdefault("replace", {})
            meta_map = s.setdefault("replace_meta", {})
            pairs = s.get("pairs", [])
            count = 0
            for idx, res in s.get("cache", {}).items():
                if res.error:
                    continue
                if (res.stats.get("diff", 0) or 0) > 0:
                    rep[idx] = bool(replace)
                    if replace:
                        count += 1
                        if 0 <= idx < len(pairs):
                            pa, pb = pairs[idx]
                            meta = self._meta_from_result(pa, pb, res)
                            if meta is not None:
                                meta_map[idx] = meta
            if not replace:
                for idx in list(rep.keys()):
                    if not rep.get(idx):
                        del rep[idx]
            for meta_key in list(meta_map.keys()):
                if not rep.get(meta_key):
                    del meta_map[meta_key]
            pending = len(pairs) - len(s.get("cache", {}))
        out = {"ok": True, "marked": count if replace else 0, "pending": max(pending, 0)}
        if replace and pending > 0:
            out["warn"] = tr("{pending} not compared (click Compare).", pending=pending)
        return out

    def ui_replace_candidates(self):
        """Episodes with changes per batch for the pick dialog (all batches)."""
        if self._mode != "replace":
            return {"batches": []}
        out = []
        with self._lock:
            for key in self._batch_order:
                b = self._batches.get(key)
                if not b:
                    continue
                s = b.get("session")
                pairs = list(s.get("pairs", [])) if s else self._batch_pairs(b)
                shorts = [ep_label(i, pa) for i, (pa, _pb) in enumerate(pairs)]
                marks = (
                    s.get("replace", {}) if s else b.get("initial_replace", {})
                ) or {}
                items = []
                for idx, short in enumerate(shorts):
                    res = s.get("cache", {}).get(idx) if s else None
                    if res is None:
                        items.append(
                            {
                                "idx": idx,
                                "short": short,
                                "pending": True,
                                "replace": bool(marks.get(idx, False)),
                            }
                        )
                        continue
                    if res.error:
                        items.append(
                            {
                                "idx": idx,
                                "short": short,
                                "error": res.error,
                                "replace": bool(marks.get(idx, False)),
                            }
                        )
                        continue
                    diff = res.stats.get("diff", 0) or 0
                    items.append(
                        {
                            "idx": idx,
                            "short": short,
                            "diff": diff,
                            "summary": compar.summary_line(res.stats),
                            "replace": bool((s.get("replace", {}) or {}).get(idx, False)),
                        }
                    )
                out.append(
                    {
                        "key": key,
                        "label": b.get("label", ""),
                        "items": items,
                    }
                )
        return {"batches": out}

    def ui_replace_set(self, sel):
        """Exact replace selection across batches (from the pick dialog)."""
        if self._mode != "replace":
            return {"error": tr("Not available in free comparison.")}
        if not isinstance(sel, dict):
            return {"error": tr("Invalid selection")}
        marked = 0
        state_map = {}
        warnings = []
        with self._lock:
            for key, idxs in (sel or {}).items():
                key = str(key)
                b = self._batches.get(key)
                if b is None:
                    continue
                try:
                    wanted = {int(i) for i in (idxs or [])}
                except (TypeError, ValueError):
                    continue
                s = b.get("session")
                if s is None:
                    pairs = self._batch_pairs(b)
                    old_marks = dict(b.get("initial_replace", {}) or {})
                    old_meta = dict(b.get("initial_replace_meta", {}) or {})
                    new_marks = {
                        int(i): True
                        for i in wanted
                        if 0 <= int(i) < len(pairs) and int(i) in old_marks
                    }
                    if new_marks != old_marks:
                        b["marks_touched"] = True
                    b["initial_replace"] = new_marks
                    b["initial_replace_meta"] = {
                        i: old_meta[i] for i in new_marks if i in old_meta
                    }
                    state_map[key] = {str(k): True for k in new_marks}
                    marked += len(new_marks)
                    continue
                old_rep = dict(s.get("replace", {}) or {})
                rep = s.setdefault("replace", {})
                rep.clear()
                meta_map = s.setdefault("replace_meta", {})
                pairs = s.get("pairs", [])
                for idx in wanted:
                    if idx < 0 or idx >= len(pairs):
                        continue
                    res = s.get("cache", {}).get(idx)
                    if res is None or res.error:
                        # Pending or failed episode: keep an existing mark,
                        # never create one without a comparison result.
                        if old_rep.get(idx):
                            rep[idx] = True
                            marked += 1
                        continue
                    if (res.stats.get("diff", 0) or 0) <= 0:
                        continue
                    rep[idx] = True
                    marked += 1
                    pa, pb = pairs[idx]
                    meta = self._meta_from_result(pa, pb, res)
                    if meta is not None:
                        meta_map[idx] = meta
                for meta_key in list(meta_map.keys()):
                    if meta_key not in rep:
                        del meta_map[meta_key]
                state_map[key] = {str(k): True for k in rep}
        out = {"ok": True, "marked": marked, "replace": state_map}
        if warnings:
            out["warn"] = "; ".join(warnings)
        return out

    def ui_get_replace(self):
        if self._mode != "replace":
            return {"replace": {}}
        s = self._session
        if not s:
            return {"replace": {}}
        with self._lock:
            return {"replace": {str(k): bool(v) for k, v in s.get("replace", {}).items()}}

    def ui_close(self):
        """Close the viewer window (called after a successful apply)."""
        try:
            if self._window is not None:
                self._window.destroy()
                self._window = None
        except Exception:
            pass
        return {"ok": True}

    @staticmethod
    def _meta_decision(key, label, idx, meta):
        old_tid = str(meta.get("old_tid") or "")
        return {
            "batch_key": key,
            "batch_label": label,
            "video": str(meta.get("video") or ""),
            "external": str(meta.get("external") or ""),
            "internal_tid": old_tid,
            "internal_props": {
                "id": old_tid,
                "language": str(meta.get("language_code") or ""),
                "language_legacy": str(meta.get("language_legacy") or ""),
                "name": str(meta.get("track_name") or ""),
                "codec": "",
                "codec_id": "",
                "default": bool(meta.get("default")),
                "forced": bool(meta.get("forced")),
            },
            "stats": {},
            "index": idx,
        }

    def ui_apply_replace(self, dry_run=False, expected_count=None, expected_scope=None):
        """Dump result.json with marked decisions. Never muxes.

        With dry_run=True only returns count/scope without writing, so the
        viewer can confirm before committing an empty selection. Optional
        expected_count/expected_scope guard the commit against background
        comparisons finishing between preview and commit.
        """
        if not self._result_path:
            if self._mode != "replace":
                return {"error": tr("Not available in free comparison.")}
            return {"error": tr("Missing result path (--result absent).")}
        if self._mode != "replace":
            return {"error": tr("Not available in free comparison.")}
        if not _valid_result_path(self._result_path):
            return {"error": tr("Refusing to write outside CompareSessions dir.")}
        with self._lock:
            self._stash_active()
            # Snapshot under lock; workers only append new cache entries.
            snap = []
            for key in self._batch_order or [None]:
                if key is None:
                    s, b = self._session, None
                else:
                    b = self._batches.get(key)
                    s = b.get("session") if b else None
                if key is None:
                    if not s:
                        continue
                    snap.append(
                        (
                            key,
                            "",
                            list(s.get("pairs", [])),
                            dict(s.get("replace", {})),
                            dict(s.get("cache", {})),
                            dict(s.get("replace_meta", {}) or {}),
                            True,
                        )
                    )
                    continue
                b = b or {}
                if s is None:
                    if not b.get("marks_touched"):
                        continue
                    snap.append(
                        (
                            str(key),
                            b.get("label", ""),
                            self._batch_pairs(b),
                            dict(b.get("initial_replace", {}) or {}),
                            {},
                            dict(b.get("initial_replace_meta", {}) or {}),
                            False,
                        )
                    )
                    continue
                snap.append(
                    (
                        str(key),
                        b.get("label", ""),
                        list(s.get("pairs", [])),
                        dict(s.get("replace", {})),
                        dict(s.get("cache", {})),
                        dict(s.get("replace_meta", {}) or {}),
                        True,
                    )
                )
        decisions = []
        all_tabs = []
        for key, label, pairs, rep, cache, meta, has_session in snap:
            all_tabs.append(str(key))
            for idx, (pa, pb) in enumerate(pairs):
                if not rep.get(idx):
                    continue
                res = cache.get(idx) if has_session else None
                if res is not None and not res.error:
                    if (res.stats.get("diff", 0) or 0) <= 0:
                        continue
                    track = res.track or {}
                    decisions.append(
                        {
                            "batch_key": key,
                            "batch_label": label,
                            "video": pa if is_mkv(pa) else (pb if is_mkv(pb) else pa),
                            "external": pb if is_sub(pb) else (pa if is_sub(pa) else pb),
                            "internal_tid": res.tid,
                            "internal_props": (
                                {
                                    "id": track.get("id"),
                                    "language": track.get("language_ietf")
                                    or track.get("language")
                                    or "",
                                    "language_legacy": track.get("language") or "",
                                    "name": track.get("name") or "",
                                    "codec": track.get("codec") or "",
                                    "codec_id": track.get("codec_id") or "",
                                    "default": bool(track.get("default")),
                                    "forced": bool(track.get("forced")),
                                }
                                if track
                                else None
                            ),
                            "stats": res.stats,
                            "index": idx,
                        }
                    )
                    continue
                # Pending / failed / unbegun batch: keep the prior stored
                # decision metadata so a kept mark is not lost on apply.
                meta_item = meta.get(idx)
                if meta_item:
                    decisions.append(self._meta_decision(key, label, idx, meta_item))
        if len(decisions) > 100000:
            return {"error": tr("Too many decisions, refusing to write.")}
        if not dry_run and expected_count is not None:
            try:
                want_count = int(expected_count)
                want_scope = (
                    int(expected_scope) if expected_scope is not None else len(all_tabs)
                )
            except (TypeError, ValueError):
                want_count = None
                want_scope = None
            if want_count is not None and (
                len(decisions) != want_count or len(all_tabs) != want_scope
            ):
                return {
                    "error": tr(
                        "The comparison changed in the meantime; please try again."
                    )
                }
        if not all_tabs and not decisions:
            return {
                "ok": True,
                "count": 0,
                "scope": 0,
                "dry_run": bool(dry_run),
            }
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "count": len(decisions),
                "scope": len(all_tabs),
            }
        try:
            tmp = self._result_path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "decisions": decisions,
                        "tabs": all_tabs,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
            os.replace(tmp, self._result_path)
        except OSError as e:
            return {"error": tr("Could not write result file: {error}", error=e)}
        return {
            "ok": True,
            "written": self._result_path,
            "count": len(decisions),
            "scope": len(all_tabs),
        }


def _valid_result_path(path) -> bool:
    """Only allow writes inside the GUI CompareSessions dir."""
    try:
        from pathlib import Path

        p = Path(path).resolve()
        if os.name == "nt":
            appdata = os.environ.get("APPDATA", "")
            base = Path(appdata) / "MKV Muxing Batch GUI" / "CompareSessions"
        else:
            base = Path.home() / ".local/share/MKV Muxing Batch GUI/CompareSessions"
        return base.resolve() in p.parents
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description="Batch subtitle comparator")
    parser.add_argument("--session", dest="session", default=None)
    parser.add_argument("--result", dest="result", default=None)
    args = parser.parse_args()

    if webview is None:
        print(tr("Missing pywebview: pip install pywebview"), file=sys.stderr)
        raise SystemExit(2)
    if not args.session:
        print(
            tr("Missing --session (this viewer only opens preloaded)."),
            file=sys.stderr,
        )
        raise SystemExit(2)

    try:
        data = load_session_file(args.session)
    except (OSError, ValueError, TypeError) as e:
        print(tr("Could not read the session: {error}", error=e), file=sys.stderr)
        raise SystemExit(2)
    set_language(data.get("lang"))
    api = Api()
    mode = data.get("mode") or "replace"
    tool_dir = data.get("tool_dir") or None
    if not tool_dir or not os.path.isdir(tool_dir):
        tool_dir = None
        for b in data.get("batches", []):
            td = (b.get("internal_ref") or {}).get("tool_dir")
            if td and os.path.isdir(td):
                tool_dir = td
                break
    if tool_dir and not os.environ.get("MKVTOOLNIX_PATH"):
        os.environ["MKVTOOLNIX_PATH"] = tool_dir
    if mode == "free":
        api.load_free_session(
            data,
            result_path=args.result,
            options=data.get("options", {}),
            session_path=args.session,
        )
    else:
        api.load_batches(
            data.get("batches", []),
            result_path=args.result,
            options=data.get("options", {}),
            session_path=args.session,
        )
    try:
        ttl = int((data.get("options", {}) or {}).get("cacheTtl", CACHE_TTL_DAYS))
    except (TypeError, ValueError):
        ttl = CACHE_TTL_DAYS
    try:
        n, mb = cleanup_cache(ttl)
        if n:
            print(f"[cache] {n} extracciones caducadas borradas ({mb:.1f} MB)")
    except Exception as e:
        print(f"[cache] limpieza omitida: {e}")
    index = os.path.join(WEB_DIR, "index.html")
    window = webview.create_window(
        (
            tr("Free subtitle comparison")
            if mode == "free"
            else tr("Batch subtitle comparator")
        ),
        url=index,
        js_api=api,
        width=1380,
        height=880,
        min_size=(1024, 640),
    )
    api._window = window
    webview.start(debug=False)


if __name__ == "__main__":
    main()
