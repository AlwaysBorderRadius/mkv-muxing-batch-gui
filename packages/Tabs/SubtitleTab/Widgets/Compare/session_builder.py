"""Build session.json for the vendored comparator from GlobalSetting."""

import json
import logging
import time
import uuid
from pathlib import Path

from packages.Startup import GlobalFiles
from packages.Tabs.GlobalSetting import GlobalSetting

SESSIONS_DIRNAME = "CompareSessions"
SESSION_MAX_AGE_DAYS = 7
SESSION_KEEP_NEWEST = 20


def _str_list(values) -> list[str]:
    if values is None:
        return []
    if isinstance(values, (str, bytes, Path)):
        raise TypeError("Expected a list of paths, got a single value.")
    return [str(v) for v in values]


def collect_compare_batches(
    only_tab: int | None = None,
) -> tuple[list[dict], list[str]]:
    """Return (batches, warnings). Only batches with TID + files."""
    batches: list[dict] = []
    warnings: list[str] = []
    videos = _str_list(GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST)
    if not videos:
        return [], ["No videos loaded in the Videos tab."]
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
            raise ValueError(f"Batch {tab_index}: invalid internal TID ({e}).")
        lang = GlobalSetting.SUBTITLE_LANGUAGE.get(tab_index, "")
        batches.append(
            {
                "key": str(tab_index),
                "label": f"Batch {tab_index} [{lang}]" if lang else f"Batch {tab_index}",
                "lang": str(lang),
                "videos": videos,
                "externals": externals,
                "internal_ref": {
                    "id": tid_int,
                    "tool_dir": str(GlobalFiles.ToolsFolderPath.resolve()),
                },
            }
        )
    if not batches:
        warnings.append("No batch has internal track + files to compare.")
    return batches, warnings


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
    for d in dirs:
        try:
            age_days = (now - d.stat().st_mtime) / 86400
            if age_days > SESSION_MAX_AGE_DAYS or len(dirs) > SESSION_KEEP_NEWEST:
                for f in d.iterdir():
                    try:
                        f.unlink()
                    except OSError as e:
                        logging.warning("Could not delete %s: %s", f, e)
                try:
                    d.rmdir()
                except OSError as e:
                    logging.warning("Could not remove %s: %s", d, e)
                dirs.remove(d)
        except OSError as e:
            logging.warning("Could not prune %s: %s", d, e)


def write_compare_session(
    batches: list[dict], dest_dir: Path | None = None
) -> tuple[Path, Path]:
    """Write session.json and reserve result.json. Return (session, result)."""
    base = dest_dir or (
        _sessions_root() / f"{int(time.time())}_{uuid.uuid4().hex[:8]}"
    )
    base.mkdir(exist_ok=True, parents=True)
    session_path = base / "session.json"
    result_path = base / "result.json"
    payload = {
        "batches": batches,
        "options": {"fmt": True, "ws": False, "num": True, "tol": 500, "fast": True},
    }
    with open(session_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    prune_compare_sessions()
    return session_path, result_path


def read_compare_result(result_path: Path) -> tuple[list[dict], str | None]:
    """Read result.json. Return (decisions, error). Missing file = cancelled."""
    try:
        if not result_path.exists():
            return [], "Comparator closed without applying (no result.json)."
        with open(result_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return [], f"Could not read result file: {e}"
    decisions = data.get("decisions", [])
    if not isinstance(decisions, list):
        return [], "result.json has unexpected format."
    return decisions, None
