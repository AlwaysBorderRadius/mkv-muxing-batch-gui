"""Persistent cr-subfix variant history with age-based retention."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import sys
import threading
import time

_log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
DEFAULT_HISTORY_MAX_AGE_DAYS = 30
MAX_HISTORY_MAX_AGE_DAYS = 365
APP_DIR_NAME = "MKV Muxing Batch GUI"
HISTORY_DIRNAME = "CrSubfixHistory"
OUTPUT_DIRNAME = "CrSubfixOutput"
LOCK_FILENAME = ".lock"
HISTORY_LANES = ("es", "en", "lat")

_history_lock = threading.RLock()


def appdata_dir() -> str:
    app_data = os.environ.get("APPDATA")
    if not app_data:
        home = os.path.expanduser("~")
        if sys.platform == "win32":
            app_data = os.path.join(home, "AppData", "Roaming")
        elif sys.platform == "darwin":
            app_data = os.path.join(home, "Library", "Application Support")
        else:
            app_data = os.environ.get("XDG_DATA_HOME") or os.path.join(
                home, ".local", "share"
            )
    return os.path.join(app_data, APP_DIR_NAME)


def history_dir() -> str:
    return os.path.join(appdata_dir(), HISTORY_DIRNAME)


def output_root() -> str:
    return os.path.join(appdata_dir(), OUTPUT_DIRNAME)


def clamp_max_age_days(value: object) -> int:
    try:
        days = int(value)
    except (TypeError, ValueError):
        return DEFAULT_HISTORY_MAX_AGE_DAYS
    return max(1, min(MAX_HISTORY_MAX_AGE_DAYS, days))


def _canonical_path(path: object) -> str:
    text = str(path or "").strip()
    if not text:
        return ""
    try:
        return os.path.normcase(os.path.realpath(os.path.abspath(text)))
    except OSError:
        return os.path.normcase(os.path.abspath(text))


def episode_fingerprint(
    video_path: str,
    selection: dict | None,
    prompt_version: str = "",
) -> str:
    """Stable identity for one video + selected witness lanes + prompt version."""
    chosen = selection if isinstance(selection, dict) else {}
    try:
        stat = os.stat(video_path)
        size = int(stat.st_size)
        mtime_ns = int(stat.st_mtime_ns)
    except OSError:
        size = -1
        mtime_ns = -1
    payload = {
        "video": _canonical_path(video_path),
        "size": size,
        "mtimeNs": mtime_ns,
        "selection": {lane: str(chosen.get(lane) or "") for lane in HISTORY_LANES},
        "promptVersion": str(prompt_version or ""),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(encoded).hexdigest()[:24]


def _safe_fingerprint(fingerprint: object) -> str:
    text = str(fingerprint or "").strip()
    clean = "".join(ch for ch in text if ch.isalnum() or ch in "-_")
    return clean[:64]


def history_file_path(fingerprint: str) -> str:
    clean = _safe_fingerprint(fingerprint)
    return os.path.join(history_dir(), f"{clean}.json")


def _norm_path(path: object) -> str:
    text = str(path or "").strip()
    if not text:
        return ""
    try:
        return os.path.abspath(text)
    except OSError:
        return text


def _path_key(path: object) -> str:
    value = _norm_path(path)
    return os.path.normcase(value) if value else ""


def _is_under(path: str, root: str) -> bool:
    if not path or not root:
        return False
    try:
        root_abs = os.path.abspath(root)
        return os.path.commonpath([os.path.abspath(path), root_abs]) == root_abs
    except (OSError, ValueError):
        return False


def _output_top_dir(path: str, root: str) -> str:
    try:
        root_abs = os.path.abspath(root)
        rel = os.path.relpath(os.path.abspath(path), root_abs)
    except (OSError, ValueError):
        return ""
    if not rel or rel == os.curdir or rel.startswith(os.pardir):
        return ""
    part = rel.split(os.sep)[0]
    if not part or part in (os.curdir, os.pardir):
        return ""
    return os.path.join(root_abs, part)


def _sanitize_changes(raw: object) -> list[dict]:
    changes: list[dict] = []
    if not isinstance(raw, list):
        return changes
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            cue_id = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        changes.append(
            {
                "id": cue_id,
                "es": str(entry.get("es") or ""),
                "fixed_plain": str(entry.get("fixed_plain") or ""),
                "reason": str(entry.get("reason") or ""),
            }
        )
    return changes


def _sanitize_record(record: object, fallback_key: str = "") -> dict | None:
    if not isinstance(record, dict):
        return None
    key = str(record.get("key") or fallback_key or "").strip()[:200]
    model = str(record.get("model") or "").strip()[:100]
    reasoning = str(record.get("reasoning") or "").strip()[:40]
    fixed_path = _norm_path(record.get("fixed_path"))
    if not key or not model or not fixed_path:
        return None
    stats = record.get("stats") if isinstance(record.get("stats"), dict) else {}
    warnings_raw = record.get("warnings")
    warnings = (
        [str(item) for item in warnings_raw if str(item)]
        if isinstance(warnings_raw, list)
        else []
    )
    try:
        blocks = int(record.get("blocks") or 0)
    except (TypeError, ValueError):
        blocks = 0
    try:
        failed_blocks = int(record.get("failed_blocks") or 0)
    except (TypeError, ValueError):
        failed_blocks = 0
    elapsed = record.get("elapsed_s")
    if not isinstance(elapsed, (int, float)):
        elapsed = None
    try:
        created_at = float(record.get("created_at") or 0.0)
    except (TypeError, ValueError):
        created_at = 0.0
    return {
        "key": key,
        "model": model,
        "reasoning": reasoning,
        "changes": _sanitize_changes(record.get("changes")),
        "stats": dict(stats),
        "warnings": warnings,
        "blocks": blocks,
        "failed_blocks": failed_blocks,
        "elapsed_s": elapsed,
        "fixed_path": fixed_path,
        "report_path": _norm_path(record.get("report_path")),
        "report_md": _norm_path(record.get("report_md")),
        "created_at": created_at,
    }


def _record_files(record: dict) -> list[str]:
    files = []
    for field in ("fixed_path", "report_path", "report_md"):
        value = _norm_path(record.get(field))
        if value and value not in files:
            files.append(value)
    return files


def _acquire_os_lock(handle) -> None:
    if os.name == "nt":
        import msvcrt

        deadline = time.time() + 10.0
        while True:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                if time.time() >= deadline:
                    raise
                time.sleep(0.05)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _release_os_lock(handle) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def _process_lock():
    handle = None
    try:
        os.makedirs(history_dir(), exist_ok=True)
        handle = open(  # noqa: SIM115 - kept open across the yield
            os.path.join(history_dir(), LOCK_FILENAME), "a+b"
        )
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"x")
            handle.flush()
        _acquire_os_lock(handle)
    except OSError:
        _log.warning("Could not lock cr-subfix history", exc_info=True)
        if handle is not None:
            handle.close()
            handle = None
        yield
        return
    try:
        yield
    finally:
        try:
            _release_os_lock(handle)
        finally:
            handle.close()


@contextlib.contextmanager
def _locked():
    with _history_lock, _process_lock():
        yield


def _read_document(path: str) -> tuple[dict | None, str]:
    """Return (document, status); status: ok, missing, unreadable, corrupt."""
    if not os.path.isfile(path):
        return None, "missing"
    try:
        with open(path, "r", encoding="utf-8") as history_file:
            data = json.load(history_file)
    except OSError:
        _log.warning("Could not read cr-subfix history %s", path, exc_info=True)
        return None, "unreadable"
    except ValueError:
        return None, "corrupt"
    if not isinstance(data, dict) or not isinstance(data.get("variants"), dict):
        return None, "corrupt"
    return data, "ok"


def _write_document(fingerprint: str, meta: dict, variants: dict[str, dict]) -> bool:
    clean_fp = _safe_fingerprint(fingerprint)
    if not clean_fp:
        return False
    directory = history_dir()
    path = history_file_path(clean_fp)
    payload = {
        "schema": SCHEMA_VERSION,
        "fingerprint": clean_fp,
        "video": str(meta.get("video") or ""),
        "selection": {
            lane: str((meta.get("selection") or {}).get(lane) or "")
            for lane in HISTORY_LANES
        }
        if isinstance(meta.get("selection"), dict)
        else {lane: "" for lane in HISTORY_LANES},
        "promptVersion": str(meta.get("prompt_version") or ""),
        "updatedAt": time.time(),
        "variants": variants,
    }
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    try:
        os.makedirs(directory, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as history_file:
            json.dump(payload, history_file, ensure_ascii=False, indent=2)
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.05 * (attempt + 1))
    except OSError:
        _log.warning("Could not write cr-subfix history %s", path, exc_info=True)
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except OSError:
            _log.warning("Could not remove history temp file %s", tmp)
    return False


def load_episode_history(
    fingerprint: str, max_age_days: int | None = None
) -> dict[str, dict]:
    """Return ready variants for a fingerprint (only records with existing files)."""
    clean_fp = _safe_fingerprint(fingerprint)
    if not clean_fp:
        return {}
    cutoff = None
    if max_age_days is not None:
        days = clamp_max_age_days(max_age_days)
        cutoff = time.time() - days * 86400
    with _locked():
        document, status = _read_document(history_file_path(clean_fp))
    if status != "ok" or document is None:
        return {}
    variants: dict[str, dict] = {}
    for raw_key, raw_record in document["variants"].items():
        clean = _sanitize_record(raw_record, str(raw_key))
        if clean is None or not os.path.isfile(clean["fixed_path"]):
            continue
        if cutoff is not None and clean["created_at"] < cutoff:
            continue
        for report_field in ("report_path", "report_md"):
            value = clean.get(report_field)
            if value and not os.path.isfile(value):
                clean[report_field] = ""
        variants[clean["key"]] = clean
    return variants


def upsert_variant(fingerprint: str, meta: dict, variant: dict) -> bool:
    """Persist or replace one variant for an episode fingerprint."""
    clean_fp = _safe_fingerprint(fingerprint)
    if not clean_fp:
        return False
    clean = _sanitize_record(variant, str(variant.get("key") or ""))
    if clean is None or not os.path.isfile(clean["fixed_path"]):
        return False
    with _locked():
        path = history_file_path(clean_fp)
        document, status = _read_document(path)
        if status == "unreadable":
            _log.warning("Skipping cr-subfix history update: %s", path)
            return False
        if status == "corrupt":
            _log.warning("Replacing corrupt cr-subfix history %s", path)
        if document is None:
            document = {}
        existing: dict[str, dict] = {}
        raw_variants = document.get("variants")
        if isinstance(raw_variants, dict):
            for raw_key, raw_record in raw_variants.items():
                item = _sanitize_record(raw_record, str(raw_key))
                if item is not None and os.path.isfile(item["fixed_path"]):
                    existing[item["key"]] = item
        existing[clean["key"]] = clean
        write_meta = {
            "video": meta.get("video") or document.get("video") or "",
            "selection": (
                meta.get("selection")
                if isinstance(meta.get("selection"), dict)
                else document.get("selection")
            ),
            "prompt_version": meta.get("prompt_version")
            or document.get("promptVersion")
            or "",
        }
        return _write_document(clean_fp, write_meta, existing)


def _remove_file(path: str, stats: dict) -> None:
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    try:
        os.remove(path)
    except OSError:
        return
    stats["files_removed"] += 1
    stats["freed_bytes"] += size


def _remove_dir(path: str, stats: dict) -> None:
    if not os.path.isdir(path):
        return
    for root, dirs, names in os.walk(path, topdown=False):
        for name in names:
            _remove_file(os.path.join(root, name), stats)
        for name in dirs:
            try:
                os.rmdir(os.path.join(root, name))
            except OSError:
                continue
    try:
        os.rmdir(path)
    except OSError:
        pass


def _artifact_dir(path: str) -> str:
    return os.path.dirname(os.path.abspath(path)) if path else ""


def cleanup_history(max_age_days: int | None = None) -> dict:
    """Delete history variants older than max_age_days and unreferenced outputs."""
    days = clamp_max_age_days(
        DEFAULT_HISTORY_MAX_AGE_DAYS if max_age_days is None else max_age_days
    )
    cutoff = time.time() - days * 86400
    stats = {
        "variants_removed": 0,
        "files_removed": 0,
        "freed_bytes": 0,
        "kept_variants": 0,
        "history_max_age_days": days,
    }
    out_root = output_root()
    referenced_files: set[str] = set()
    candidate_dirs: set[str] = set()
    with _locked():
        h_dir = history_dir()
        if os.path.isdir(h_dir):
            try:
                names = sorted(os.listdir(h_dir))
            except OSError:
                names = []
            for name in names:
                path = os.path.join(h_dir, name)
                if not os.path.isfile(path) or name == LOCK_FILENAME:
                    continue
                if name.endswith(".part"):
                    _remove_file(path, stats)
                    continue
                if not name.endswith(".json"):
                    continue
                document, status = _read_document(path)
                if status == "unreadable":
                    _log.warning("Skipping unreadable cr-subfix history %s", path)
                    continue
                if status != "ok" or document is None:
                    if status == "corrupt":
                        _log.warning("Removing corrupt cr-subfix history %s", path)
                        _remove_file(path, stats)
                    continue
                keep: dict[str, dict] = {}
                removed_any = False
                raw_variants = document["variants"]
                for raw_key, raw_record in raw_variants.items():
                    clean = _sanitize_record(raw_record, str(raw_key))
                    valid = (
                        clean is not None
                        and os.path.isfile(clean["fixed_path"])
                        and clean["created_at"] >= cutoff
                    )
                    if not valid:
                        removed_any = True
                        stats["variants_removed"] += 1
                        if isinstance(raw_record, dict):
                            fallback = _sanitize_record(raw_record, str(raw_key))
                            paths = (
                                _record_files(fallback) if fallback else []
                            )
                        else:
                            paths = []
                        if clean is not None:
                            paths.extend(_record_files(clean))
                        for artifact in paths:
                            directory = _artifact_dir(artifact)
                            if _is_under(directory, out_root):
                                top = _output_top_dir(directory, out_root)
                                if top:
                                    candidate_dirs.add(_path_key(top))
                        continue
                    keep[clean["key"]] = clean
                if keep:
                    stats["kept_variants"] += len(keep)
                    if removed_any:
                        stem = _safe_fingerprint(name[:-5])
                        if stem:
                            meta = {
                                "video": document.get("video") or "",
                                "selection": document.get("selection"),
                                "prompt_version": document.get("promptVersion")
                                or "",
                            }
                            _write_document(stem, meta, keep)
                    for record in keep.values():
                        for artifact in _record_files(record):
                            referenced_files.add(_path_key(artifact))
                else:
                    _remove_file(path, stats)
        if os.path.isdir(out_root):
            try:
                entries = list(os.scandir(out_root))
            except OSError:
                entries = []
            for entry in entries:
                path = os.path.abspath(entry.path)
                if entry.is_dir():
                    try:
                        has_reference = False
                        for root, _dirs, names in os.walk(path):
                            for name in names:
                                candidate = _path_key(
                                    os.path.join(root, name)
                                )
                                if candidate in referenced_files:
                                    has_reference = True
                                    break
                            if has_reference:
                                break
                        mtime = entry.stat().st_mtime
                    except OSError:
                        continue
                    if has_reference:
                        continue
                    if _path_key(path) in candidate_dirs or mtime < cutoff:
                        _remove_dir(path, stats)
                else:
                    if _path_key(path) in referenced_files:
                        continue
                    try:
                        mtime = entry.stat().st_mtime
                    except OSError:
                        continue
                    if mtime < cutoff:
                        _remove_file(path, stats)
    return stats


def clear_history() -> dict:
    """Delete all persisted history and generated correction artifacts."""
    stats = {
        "variants_removed": 0,
        "files_removed": 0,
        "freed_bytes": 0,
    }
    with _locked():
        h_dir = history_dir()
        if os.path.isdir(h_dir):
            try:
                names = sorted(os.listdir(h_dir))
            except OSError:
                names = []
            for name in names:
                if name == LOCK_FILENAME:
                    continue
                path = os.path.join(h_dir, name)
                if os.path.isfile(path):
                    if name.endswith(".json"):
                        document, status = _read_document(path)
                        if status == "ok" and document is not None:
                            stats["variants_removed"] += len(
                                document["variants"]
                            )
                    _remove_file(path, stats)
                elif os.path.isdir(path):
                    _remove_dir(path, stats)
        out_root = output_root()
        if os.path.isdir(out_root):
            try:
                names = sorted(os.listdir(out_root))
            except OSError:
                names = []
            for name in names:
                path = os.path.join(out_root, name)
                if os.path.isdir(path):
                    _remove_dir(path, stats)
                elif os.path.isfile(path):
                    _remove_file(path, stats)
    return stats


def history_stats() -> tuple[int, int]:
    """Return (variant count, approximate total bytes of history + artifacts)."""
    variant_count = 0
    referenced: set[str] = set()
    total_bytes = 0
    with _locked():
        h_dir = history_dir()
        if os.path.isdir(h_dir):
            try:
                names = sorted(os.listdir(h_dir))
            except OSError:
                names = []
            for name in names:
                if name == LOCK_FILENAME:
                    continue
                path = os.path.join(h_dir, name)
                if not os.path.isfile(path):
                    continue
                try:
                    total_bytes += os.path.getsize(path)
                except OSError:
                    pass
                if not name.endswith(".json"):
                    continue
                document, status = _read_document(path)
                if status != "ok" or document is None:
                    continue
                raw_variants = document["variants"]
                for raw_key, raw_record in raw_variants.items():
                    clean = _sanitize_record(raw_record, str(raw_key))
                    if clean is None or not os.path.isfile(clean["fixed_path"]):
                        continue
                    variant_count += 1
                    for artifact in _record_files(clean):
                        normalized = _path_key(artifact)
                        if normalized not in referenced:
                            referenced.add(normalized)
                            try:
                                total_bytes += os.path.getsize(artifact)
                            except OSError:
                                pass
    return variant_count, total_bytes
