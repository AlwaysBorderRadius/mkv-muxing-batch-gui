"""Store and match comparator replace decisions to queue rows."""

import logging
import os
from pathlib import Path

from packages.Startup.PreDefined import ISO_639_2_LANGUAGES, language_code_to_display
from packages.Tabs.GlobalSetting import GlobalSetting

STORE_CAP = 5000


def _norm(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def make_key(video_abs, tab_index: int) -> str:
    return f"{_norm(video_abs)}||{int(tab_index)}"


def _tab_of_key(key: str) -> int | None:
    try:
        return int(key.rsplit("||", 1)[1])
    except (ValueError, IndexError):
        return None


def clear_replace_for_tab(tab_index: int) -> None:
    store = GlobalSetting.SUBTITLE_REPLACE_DECISIONS
    for key in [k for k in store if _tab_of_key(k) == int(tab_index)]:
        del store[key]


def clear_tabs_replace(tabs) -> int:
    """Drop stored decisions for the given tabs (dialog scope)."""
    store = GlobalSetting.SUBTITLE_REPLACE_DECISIONS
    wanted = set()
    for tab in tabs or []:
        try:
            wanted.add(int(tab))
        except (TypeError, ValueError):
            continue
    doomed = [
        k for k in store
        if _tab_of_key(k) is not None and _tab_of_key(k) in wanted
    ]
    for key in doomed:
        del store[key]
    return len(doomed)


def clear_all_replace() -> int:
    """Drop every stored decision. Used when Apply carries none."""
    store = GlobalSetting.SUBTITLE_REPLACE_DECISIONS
    count = len(store)
    store.clear()
    return count


def tab_used_comparator(tab_index: int) -> bool:
    """True if the comparator stored any decision for this tab (batch)."""
    try:
        wanted = int(tab_index)
    except (TypeError, ValueError):
        return False
    return any(
        _tab_of_key(k) == wanted
        for k in GlobalSetting.SUBTITLE_REPLACE_DECISIONS
    )


def row_will_skip_external(video_abs, tab_index) -> bool:
    """True if this row's external will be skipped at queue build.

    The tab went through the comparator but the row has no valid
    decision (not marked), so the file is omitted instead of muxed.
    """
    if not video_abs:
        return False
    try:
        tab = int(tab_index)
    except (TypeError, ValueError):
        return False
    if not tab_used_comparator(tab):
        return False
    return get_replace_for_row(video_abs, tab) is None


def resolve_replace_language(replace: dict) -> str:
    """Language for a replaced row: bulk retag wins over inherited tag.

    If the user retagged the old track via Modify old tracks, the new
    (replacing) track must carry the fixed tag instead of the stale
    internal one. Falls back to the decision's inherited language.
    """
    base = str((replace or {}).get("language") or "")
    # NOTE: bulk.language may hold a raw BCP 47 code unknown to the
    # display list (e.g. es-419); the strict display check below then
    # falls back to inherit instead of propagating it. Safe default;
    # revisit only if retags with rare codes must carry over.
    try:
        if not GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_MODIFIED_ACTIVATED:
            return base
        tid = str((replace or {}).get("old_tid") or "")
        if not tid:
            return base
        bulk = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.get(tid)
        if bulk is None:
            return base
        lang = str(getattr(bulk, "language", "") or "")
        if not lang or lang == "[Old]":
            return base
        if lang not in ISO_639_2_LANGUAGES:
            return base
        return lang
    except (AttributeError, TypeError):
        return base


def prune_replace_store() -> None:
    """Drop stale entries and cap size (bounded global)."""
    store = GlobalSetting.SUBTITLE_REPLACE_DECISIONS
    for key in [k for k in store if get_replace_for_row(*_split_key(k)) is None]:
        del store[key]
    overflow = len(store) - STORE_CAP
    if overflow > 0:
        for key in list(store.keys())[:overflow]:
            del store[key]
        logging.warning("Replace store capped, dropped %d oldest.", overflow)


def _split_key(key: str) -> tuple:
    try:
        video, tab = key.rsplit("||", 1)
        return video, int(tab)
    except (ValueError, AttributeError):
        return "", -1


def _validate_decision(decision: dict) -> tuple[dict | None, str | None]:
    """Return (stored_entry, skip_reason). Never raises on bad input."""
    try:
        video = str(decision.get("video", ""))
        external = str(decision.get("external", ""))
        tab = int(decision.get("batch_key"))
        tid = str(decision.get("internal_tid"))
    except (TypeError, ValueError):
        return None, "Decision with missing video/external/tab/tid."
    if not video or not external or not tid or tid == "None":
        return None, "Decision with missing video/external/tab/tid."
    videos = [str(v) for v in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST]
    norm_videos = [_norm(v) for v in videos]
    if _norm(video) not in norm_videos:
        return None, f"Video no longer loaded: {Path(video).name}."
    row = norm_videos.index(_norm(video))
    tab_files = [
        str(p)
        for p in GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.get(tab, [])
    ]
    if row >= len(tab_files) or _norm(tab_files[row]) != _norm(external):
        return None, f"External moved for batch {tab}: {Path(external).name}."
    old_infos = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_INFO
    old_ids = [str(t.id) for t in (old_infos[row] if row < len(old_infos) else [])]
    if tid not in old_ids:
        return None, f"TID {tid} not found in {Path(video).name}."
    props = decision.get("internal_props") or {}
    display = language_code_to_display(str(props.get("language") or ""))
    if display not in ISO_639_2_LANGUAGES:
        return None, f"Unknown language code for TID {tid}."
    return (
        {
            "video": video,
            "tab": tab,
            "external": external,
            "old_tid": tid,
            "language": display,
            "track_name": str(props.get("name") or ""),
            "default": bool(props.get("default")),
            "forced": bool(props.get("forced")),
        },
        None,
    )


def save_compare_decisions(decisions: list) -> tuple[list[str], list[str]]:
    """Validate then store. Return (stored_keys, skip_reasons).

    Tabs are only cleared when at least one decision validates, so a
    fully invalid payload never wipes previous good state.
    """
    valid: list[dict] = []
    skipped: list[str] = []
    seen_claims: set[tuple[str, str]] = set()
    for decision in decisions or []:
        if not isinstance(decision, dict):
            skipped.append("Malformed decision entry.")
            continue
        entry, reason = _validate_decision(decision)
        if reason or entry is None:
            skipped.append(reason or "Invalid decision.")
            continue
        claim = (_norm(entry["video"]), entry["old_tid"])
        if claim in seen_claims:
            skipped.append(
                f"TID {entry['old_tid']} already claimed for "
                f"{Path(entry['video']).name}."
            )
            continue
        seen_claims.add(claim)
        valid.append(entry)
    exclude_tabs = {entry["tab"] for entry in valid}
    for video_norm, tid in _existing_claims(exclude_tabs):
        if (video_norm, tid) in seen_claims:
            offender = next(
                (
                    e
                    for e in valid
                    if (_norm(e["video"]), e["old_tid"]) == (video_norm, tid)
                ),
                None,
            )
            if offender is not None:
                valid.remove(offender)
                skipped.append(
                    f"TID {tid} already stored for "
                    f"{Path(offender['video']).name} (other batch)."
                )
                seen_claims.discard((video_norm, tid))
    if not valid:
        return [], skipped
    for tab in {entry["tab"] for entry in valid}:
        clear_replace_for_tab(tab)
    stored_keys: set[str] = set()
    for entry in valid:
        key = make_key(entry["video"], entry["tab"])
        GlobalSetting.SUBTITLE_REPLACE_DECISIONS[key] = entry
        stored_keys.add(key)
    prune_replace_store()
    return sorted(stored_keys), skipped


def _existing_claims(exclude_tabs: set[int]) -> set[tuple[str, str]]:
    claims: set[tuple[str, str]] = set()
    for entry in GlobalSetting.SUBTITLE_REPLACE_DECISIONS.values():
        if (
            isinstance(entry, dict)
            and entry.get("video")
            and entry.get("old_tid")
            and entry.get("tab") not in exclude_tabs
        ):
            claims.add((_norm(entry["video"]), str(entry["old_tid"])))
    return claims


def get_replace_for_row(video_abs, tab_index: int) -> dict | None:
    """Return the stored decision for (video, tab) or None.

    Revalidates row alignment so stale entries (cleared/swapped
    files) never apply: the tab's file at the video's row must be
    the decision's external, and the video must still be loaded.
    """
    if not video_abs:
        return None
    entry = GlobalSetting.SUBTITLE_REPLACE_DECISIONS.get(
        make_key(video_abs, tab_index)
    )
    if entry is None:
        return None
    norm_videos = [_norm(v) for v in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST]
    if _norm(video_abs) not in norm_videos:
        return None
    row = norm_videos.index(_norm(video_abs))
    tab_files = [
        str(p)
        for p in GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.get(tab_index, [])
    ]
    if row >= len(tab_files):
        return None
    if _norm(tab_files[row]) != _norm(entry.get("external", "")):
        return None
    return entry
