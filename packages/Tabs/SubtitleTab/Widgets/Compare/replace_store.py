"""Store and match comparator replace decisions to queue rows."""

import logging
import os
from pathlib import Path

from packages.Startup.I18n import tr
from packages.Startup.PreDefined import ISO_639_2_LANGUAGES, language_code_to_display
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.MuxSetting.Widgets.GetJsonForMkvpropeditJob import (
    is_old_track_language_changed,
    is_old_track_name_changed,
)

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
    doomed = [k for k in store if _tab_of_key(k) is not None and _tab_of_key(k) in wanted]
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
    """True if the comparator stored a valid decision for this tab (batch)."""
    try:
        wanted = int(tab_index)
    except (TypeError, ValueError):
        return False
    for key, entry in list(GlobalSetting.SUBTITLE_REPLACE_DECISIONS.items()):
        if _tab_of_key(key) != wanted or not isinstance(entry, dict):
            continue
        video = entry.get("video")
        if video and get_replace_for_row(video, wanted) is not None:
            return True
    return False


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


def resolve_replace_track_props(replace: dict) -> dict:
    """Tags for a replaced row: bulk edits win over inherited snapshot.

    Mirrors what a kept track would get from Modify old tracks: language
    (validated display name), track name, default and forced flags. The
    2/0 mapping matches the muxer (2 = yes, 0 = no; anything else,
    including initial bool/None values, means untouched, i.e. inherit).
    Order and keep/exclude rules are untouched (in-place replacement
    keeps the internal slot; the old track is always dropped).
    """
    rep = replace or {}
    base = {
        "language": str(rep.get("language") or ""),
        "track_name": str(rep.get("track_name") or ""),
        "default": bool(rep.get("default", False)),
        "forced": bool(rep.get("forced", False)),
        "delay": 0.0,
    }
    # NOTE: bulk.language may hold a raw BCP 47 code unknown to the
    # display list (e.g. es-419); the strict display check below then
    # falls back to inherit instead of propagating it. Safe default;
    # revisit only if retags with rare codes must carry over.
    try:
        if not GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_MODIFIED_ACTIVATED:
            return base
        tid = str(rep.get("old_tid") or "")
        if not tid:
            return base
        bulk = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.get(tid)
        if bulk is None:
            return base
        orig = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING_ORIGINAL.get(tid)
        out = dict(base)
        if is_old_track_language_changed(bulk, orig):
            lang = str(getattr(bulk, "language", "") or "")
            if lang and lang != "[Old]" and lang in ISO_639_2_LANGUAGES:
                out["language"] = lang
        if is_old_track_name_changed(bulk, orig):
            name = str(getattr(bulk, "track_name", "") or "")
            # An empty name means untouched here (the bulk UI has no
            # "[Old]" sentinel for names); never blank a valid snapshot.
            if name:
                out["track_name"] = name
        if getattr(bulk, "is_default", None) == 2:
            out["default"] = True
        elif getattr(bulk, "is_default", None) == 0:
            out["default"] = False
        if getattr(bulk, "is_forced", None) == 2:
            out["forced"] = True
        elif getattr(bulk, "is_forced", None) == 0:
            out["forced"] = False
        if getattr(bulk, "is_enabled", False):
            try:
                bulk_delay = float(getattr(bulk, "delay", 0.0) or 0.0)
                orig_delay = (
                    float(getattr(orig, "delay", 0.0) or 0.0) if orig is not None else 0.0
                )
            except (TypeError, ValueError):
                bulk_delay, orig_delay = 0.0, 0.0
            if abs(bulk_delay - orig_delay) > 1e-9:
                out["delay"] = bulk_delay
        return out
    except (AttributeError, TypeError, ValueError):
        # Mux path: never break the job on a malformed bulk entry; the
        # snapshot (inherit) is the safe fallback. Logged for diagnosis.
        logging.warning("resolve_replace_track_props failed, inheriting tags")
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
    missing_msg = tr("Decision with missing video/external/tab/tid.")
    try:
        video = str(decision.get("video", ""))
        external = str(decision.get("external", ""))
        tab = int(decision.get("batch_key"))
        tid = str(decision.get("internal_tid"))
    except (TypeError, ValueError):
        return None, missing_msg
    if not video or not external or not tid or tid == "None":
        return None, missing_msg
    videos = [str(v) for v in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST]
    norm_videos = [_norm(v) for v in videos]
    if _norm(video) not in norm_videos:
        return None, tr("Video no longer loaded: {file}.", file=Path(video).name)
    row = norm_videos.index(_norm(video))
    tab_files = [
        str(p) for p in GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.get(tab, [])
    ]
    if row >= len(tab_files) or _norm(tab_files[row]) != _norm(external):
        return None, tr(
            "External moved for batch {tab}: {file}.",
            tab=tab,
            file=Path(external).name,
        )
    old_infos = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_INFO
    old_ids = [str(t.id) for t in (old_infos[row] if row < len(old_infos) else [])]
    if tid not in old_ids:
        return None, tr("TID {tid} not found in {file}.", tid=tid, file=Path(video).name)
    props = decision.get("internal_props")
    if not isinstance(props, dict):
        props = {}
    raw_language = ""
    display = "Undetermined"
    for candidate in (props.get("language"), props.get("language_legacy")):
        candidate_s = str(candidate or "")
        if not candidate_s:
            continue
        display = language_code_to_display(candidate_s)
        if display not in ISO_639_2_LANGUAGES:
            continue
        if display == "Undetermined" and candidate_s.lower() != "und":
            continue
        raw_language = candidate_s
        break
    else:
        display = "Undetermined"
    if not raw_language or display not in ISO_639_2_LANGUAGES:
        return None, tr("Unknown language code for TID {tid}.", tid=tid)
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


def save_compare_decisions(
    decisions: list, scope_tabs: list | None = None
) -> tuple[list[str], list[str]]:
    """Validate then store. Return (stored_keys, skip_reasons).

    With scope_tabs (the batches shown in the compare window) every tab in
    scope is cleared before storing the valid decisions, even when the
    result is empty (explicit clear). Without scope_tabs only tabs with
    valid decisions are cleared, so a fully invalid payload never wipes
    previous good state.
    """
    valid: list[dict] = []
    skipped: list[str] = []
    seen_claims: set[tuple[str, str]] = set()
    for decision in decisions or []:
        if not isinstance(decision, dict):
            skipped.append(tr("Malformed decision entry."))
            continue
        entry, reason = _validate_decision(decision)
        if reason or entry is None:
            skipped.append(reason or tr("Invalid decision."))
            continue
        claim = (_norm(entry["video"]), entry["old_tid"])
        if claim in seen_claims:
            skipped.append(
                tr(
                    "TID {tid} already claimed for {file}.",
                    tid=entry["old_tid"],
                    file=Path(entry["video"]).name,
                )
            )
            continue
        seen_claims.add(claim)
        valid.append(entry)
    tabs_to_clear = None
    if scope_tabs is not None:
        tabs_to_clear = set()
        for raw_tab in scope_tabs:
            try:
                tabs_to_clear.add(int(raw_tab))
            except (TypeError, ValueError):
                continue
        if not tabs_to_clear:
            # Empty scope (e.g. old result.json without tabs): legacy path.
            tabs_to_clear = None
    if tabs_to_clear is not None:
        tabs_to_clear |= {entry["tab"] for entry in valid}
    exclude_tabs = (
        tabs_to_clear if tabs_to_clear is not None else {entry["tab"] for entry in valid}
    )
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
                    tr(
                        "TID {tid} already stored for {file} (other batch).",
                        tid=tid,
                        file=Path(offender["video"]).name,
                    )
                )
                seen_claims.discard((video_norm, tid))
    if tabs_to_clear is None:
        if not valid:
            return [], skipped
        tabs_to_clear = {entry["tab"] for entry in valid}
    elif not tabs_to_clear and not valid:
        return [], skipped
    for tab in tabs_to_clear:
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
    entry = GlobalSetting.SUBTITLE_REPLACE_DECISIONS.get(make_key(video_abs, tab_index))
    if not isinstance(entry, dict):
        return None
    norm_videos = [_norm(v) for v in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST]
    if _norm(video_abs) not in norm_videos:
        return None
    row = norm_videos.index(_norm(video_abs))
    tab_files = [
        str(p) for p in GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.get(tab_index, [])
    ]
    if row >= len(tab_files):
        return None
    if _norm(tab_files[row]) != _norm(entry.get("external", "")):
        return None
    return entry
