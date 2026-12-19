"""JSON/Markdown report generation and golden-reference evaluation."""

from __future__ import annotations

import bisect
import json
import os
import time
from typing import Any

from lanes import compare_text

from .qa import raw_to_plain

REPORT_VERSION = 1


def _cue_plain(cue: Any) -> str:
    plain = getattr(cue, "plain", None)
    if isinstance(plain, str):
        return plain
    return raw_to_plain(getattr(cue, "raw", ""))


def _reasons_histogram(changes: dict[int, dict]) -> dict[str, int]:
    histogram: dict[str, int] = {}
    for change in changes.values():
        reason = str(change.get("reason") or "inventada")
        histogram[reason] = histogram.get(reason, 0) + 1
    return dict(sorted(histogram.items(), key=lambda item: (-item[1], item[0])))


def build_report(
    *,
    episode_label: str,
    video_path: str,
    tracks: dict,
    changes: dict[int, dict],
    correction: dict,
    total_es_cues: int,
    reference: dict | None = None,
    duration_s: float | None = None,
) -> dict:
    usage = correction.get("usage") or {}
    reason_counts = _reasons_histogram(changes)
    change_list = []
    for cue_id in sorted(
        changes.keys(),
        key=lambda cid: (int(changes[cid].get("start_ms") or 0), cid),
    ):
        change = changes[cue_id]
        change_list.append(
            {
                "id": int(change["id"]),
                "start_ms": int(change.get("start_ms") or 0),
                "end_ms": int(change.get("end_ms") or 0),
                "style": change.get("style") or "",
                "name": change.get("name") or "",
                "reason": change.get("reason") or "inventada",
                "note": change.get("note") or "",
                "model": change.get("model") or "",
                "original_raw": change.get("raw") or "",
                "original": change.get("plain") or "",
                "fixed_raw": change.get("es") or "",
                "fixed": change.get("fixed_plain") or "",
                "en": change.get("en") or "",
                "lat": change.get("lat") or "",
            }
        )
    report = {
        "version": REPORT_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "episode": episode_label,
        "video": os.path.basename(video_path or ""),
        "video_path": os.path.abspath(video_path) if video_path else "",
        "tracks": dict(tracks or {}),
        "stats": {
            "es_cues": int(total_es_cues),
            "changes": len(change_list),
            "intact_pct": (
                round((1.0 - len(change_list) / total_es_cues) * 100.0, 2)
                if total_es_cues
                else 100.0
            ),
            "reasons": reason_counts,
            "violations": len(correction.get("violations") or []),
            "blocks": int(correction.get("blocks_total") or 0),
            "failed_blocks": len(correction.get("failed_blocks") or []),
            "cached_blocks": int(usage.get("cached_blocks") or 0),
        },
        "usage": {
            "primary_model": usage.get("models", [""])[0] if usage.get("models") else "",
            "models": list(usage.get("models") or []),
            "calls": int(usage.get("calls") or 0),
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
            "cached_tokens": int(usage.get("cached_tokens") or 0),
            "cost_usd": round(float(usage.get("cost_usd") or 0.0), 6),
            "elapsed_s": usage.get("elapsed_s", duration_s),
        },
        "blocks": list(correction.get("blocks") or []),
        "violations": list(correction.get("violations") or []),
        "changes": change_list,
    }
    if reference is not None:
        report["reference"] = reference
    return report


def report_to_markdown(report: dict) -> str:
    stats = report.get("stats") or {}
    usage = report.get("usage") or {}
    lines = [
        f"# cr-subfix report — {report.get('episode') or report.get('video') or 'episode'}",
        "",
        f"- Generated: {report.get('generated_at', '')}",
        (
            f"- Changes: {stats.get('changes', 0)} / {stats.get('es_cues', 0)} ES cues "
            f"({stats.get('intact_pct', 100.0)}% intact)"
        ),
        f"- Model(s): {', '.join(usage.get('models') or []) or 'n/a'}",
        (
            f"- Usage: {usage.get('prompt_tokens', 0)} prompt + "
            f"{usage.get('completion_tokens', 0)} completion tokens, "
            f"est. ${float(usage.get('cost_usd') or 0.0):.4f}, "
            f"{usage.get('calls', 0)} calls, {stats.get('cached_blocks', 0)} cached blocks"
        ),
        f"- Elapsed: {usage.get('elapsed_s', 0)} s",
    ]
    if stats.get("failed_blocks"):
        lines.append(
            f"- Failed blocks: {stats.get('failed_blocks')} (left unchanged; "
            "see violations)"
        )
    if report.get("tracks"):
        lines.append(f"- Tracks: `{json.dumps(report['tracks'], ensure_ascii=False)}`")
    reasons = stats.get("reasons") or {}
    if reasons:
        lines.append("")
        lines.append("## Reasons")
        lines.append("")
        lines.append(", ".join(f"`{key}`: {value}" for key, value in reasons.items()))
    ref = report.get("reference")
    if isinstance(ref, dict):
        lines.extend(
            [
                "",
                "## Reference comparison",
                "",
                f"- Reference cues matched: {ref.get('matched', 0)}",
                (
                    f"- Both changed: {ref.get('both_changed', 0)} "
                    f"(exact text match: {ref.get('exact_match', 0)})"
                ),
                f"- Only ours changed (not in reference): {ref.get('our_only_changed', 0)}",
                f"- Reference changed, we left intact: {ref.get('reference_only_changed', 0)}",
                f"- Neither changed: {ref.get('intact', 0)}",
            ]
        )
    violations = report.get("violations") or []
    if violations:
        lines.extend(["", "## Rejected / QA violations", ""])
        for entry in violations:
            cue_id = entry.get("id")
            detail = ", ".join(str(v) for v in entry.get("violations") or [])
            lines.append(
                f"- block {entry.get('block', '?')} id {cue_id if cue_id is not None else '-'} "
                f"[{entry.get('stage', '')}]: {detail}"
            )
    changes = report.get("changes") or []
    lines.extend(["", "## Changes", ""])
    if not changes:
        lines.append("_No changes accepted; output is identical to the ES source._")
    for change in changes:
        header = (
            f"### id {change['id']} · `{change['reason']}` · "
            f"{change['start_ms']}–{change['end_ms']} ms"
        )
        lines.append(header)
        if change.get("style") or change.get("name"):
            lines.append(f"- Style/Name: `{change.get('style', '')}` / `{change.get('name', '')}`")
        if change.get("note"):
            lines.append(f"- Note: {change['note']}")
        if change.get("en") or change.get("lat"):
            lines.append(f"- EN: {change.get('en', '')}")
            lines.append(f"- LAT: {change.get('lat', '')}")
        lines.append("- ES original: " + change.get("original", "").replace("\n", " / "))
        lines.append("- ES fixed: " + change.get("fixed", "").replace("\n", " / "))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_report_files(report: dict, dest_dir: str, base_name: str) -> tuple[str, str]:
    os.makedirs(dest_dir, exist_ok=True)
    json_path = os.path.join(dest_dir, f"{base_name}.report.json")
    md_path = os.path.join(dest_dir, f"{base_name}.report.md")
    with open(json_path, "w", encoding="utf-8") as report_file:
        json.dump(report, report_file, ensure_ascii=False, indent=2)
        report_file.write("\n")
    with open(md_path, "w", encoding="utf-8", newline="\n") as report_file:
        report_file.write(report_to_markdown(report))
    return json_path, md_path


def evaluate_reference(
    es_cues: list[Any],
    changes: dict[int, dict],
    reference_cues: list[Any],
    tolerance_ms: int = 250,
) -> dict:
    """Compare our accepted changes against a hand-fixed reference track."""
    ref_index: list[tuple[int, Any]] = sorted(
        ((int(getattr(cue, "start", 0) or 0), cue) for cue in reference_cues),
        key=lambda item: item[0],
    )
    ref_times = [item[0] for item in ref_index]
    stats = {
        "matched": 0,
        "both_changed": 0,
        "exact_match": 0,
        "our_only_changed": 0,
        "reference_only_changed": 0,
        "intact": 0,
        "tolerance_ms": tolerance_ms,
    }
    for cue in es_cues:
        start = int(getattr(cue, "start", 0) or 0)
        cue_id = int(getattr(cue, "idx", -1))
        pos = bisect.bisect_left(ref_times, start)
        best = None
        best_delta = None
        for candidate_pos in (pos - 1, pos):
            if 0 <= candidate_pos < len(ref_index):
                delta = abs(ref_index[candidate_pos][0] - start)
                if best_delta is None or delta < best_delta:
                    best_delta = delta
                    best = ref_index[candidate_pos][1]
        if best is None or best_delta is None or best_delta > tolerance_ms:
            continue
        stats["matched"] += 1
        orig_text = compare_text(_cue_plain(cue))
        ref_text = compare_text(_cue_plain(best))
        ref_changed = orig_text != ref_text
        our_change = changes.get(cue_id)
        our_changed = our_change is not None
        if our_changed and ref_changed:
            stats["both_changed"] += 1
            if compare_text(str(our_change.get("fixed_plain") or "")) == ref_text:
                stats["exact_match"] += 1
        elif our_changed and not ref_changed:
            stats["our_only_changed"] += 1
        elif ref_changed and not our_changed:
            stats["reference_only_changed"] += 1
        else:
            stats["intact"] += 1
    return stats
