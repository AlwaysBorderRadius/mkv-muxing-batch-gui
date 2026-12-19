"""Group four subtitle lanes into time-aligned rows (stdlib only).

Lanes are ordered by trust: EN, LAT, ES, Result. The grouping works on
overlaps, not exact start times, so a split in one track lines up with the
single cue that spans it in another track.
"""

import re
from typing import Any

LANES = ("en", "lat", "es", "result")

# Overlap needed to consider two cues from different lanes the same beat.
_MIN_OVERLAP_MS = 150
_OVERLAP_RATIO = 0.35


def _format_ms(ms: int) -> str:
    ms = max(ms, 0)
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    milli = ms % 1000
    return f"{h}:{m:02d}:{s:02d}.{milli:03d}"


def clean_text(text: str | None) -> str:
    """Normalize cue text for display/compare: trim lines, drop empty edges."""
    lines = [line.strip() for line in str(text or "").replace("\r\n", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def compare_text(text: str | None) -> str:
    """Whitespace-insensitive form used to decide whether Result changed."""
    return re.sub(r"\s+", " ", clean_text(text)).strip()


def cue_text(cue: Any) -> str:
    return clean_text(getattr(cue, "plain", ""))


def cue_dict(cue: Any) -> dict:
    text = cue_text(cue)
    return {
        "idx": int(getattr(cue, "idx", -1) or 0),
        "text": text,
        "raw": str(getattr(cue, "raw", "") or ""),
        "style": str(getattr(cue, "style", "") or ""),
        "name": str(getattr(cue, "name", "") or ""),
        "start_ms": int(getattr(cue, "start", 0) or 0),
        "end_ms": int(getattr(cue, "end", 0) or 0),
        "start": _format_ms(int(getattr(cue, "start", 0) or 0)),
        "end": _format_ms(int(getattr(cue, "end", 0) or 0)),
    }


def _overlaps_enough(a: Any, b: Any) -> bool:
    overlap = min(a.end, b.end) - max(a.start, b.start)
    if overlap <= 0:
        return False
    dur_a = max(0, a.end - a.start)
    dur_b = max(0, b.end - b.start)
    shorter = min(dur_a, dur_b)
    if shorter <= 0:
        return overlap >= _MIN_OVERLAP_MS
    need = max(_MIN_OVERLAP_MS, int(shorter * _OVERLAP_RATIO))
    return overlap >= need


class _DisjointSet:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def group_lanes(cues_by_lane: dict[str, list[Any]]) -> dict:
    """Return {"rows": [...], "stats": {...}} for four lanes.

    Every row has cells for all lanes (possibly empty lists). A lane with
    two cues overlapping one cue from another lane keeps both cues in its
    cell; the UI stacks them.
    """
    nodes = []  # (lane, cue)
    lane_nodes: dict[str, list[int]] = {lane: [] for lane in LANES}
    for lane in LANES:
        cues = list(cues_by_lane.get(lane) or [])
        cues.sort(key=lambda c: (c.start, c.end, c.idx))
        for cue in cues:
            node_id = len(nodes)
            nodes.append((lane, cue))
            lane_nodes[lane].append(node_id)

    ds = _DisjointSet(len(nodes))
    lane_list = [lane for lane in LANES if lane_nodes[lane]]
    for i, lane_a in enumerate(lane_list):
        for lane_b in lane_list[i + 1 :]:
            ids_a = lane_nodes[lane_a]
            ids_b = lane_nodes[lane_b]
            for ida in ids_a:
                a = nodes[ida][1]
                for idb in ids_b:
                    b = nodes[idb][1]
                    if b.start >= a.end:
                        break
                    if b.end <= a.start:
                        continue
                    if _overlaps_enough(a, b):
                        ds.union(ida, idb)

    groups: dict[int, list[int]] = {}
    for idx in range(len(nodes)):
        root = ds.find(idx)
        groups.setdefault(root, []).append(idx)

    rows = []
    for members in groups.values():
        cells = {lane: [] for lane in LANES}
        for idx in members:
            cells[nodes[idx][0]].append(nodes[idx][1])
        for lane in LANES:
            cells[lane].sort(key=lambda c: (c.start, c.end, c.idx))
        starts = [c.start for lane in LANES for c in cells[lane]]
        ends = [c.end for lane in LANES for c in cells[lane]]
        if not starts:
            continue
        cells = {lane: [cue_dict(c) for c in cells[lane]] for lane in LANES}
        es_text = compare_text("\n".join(c["text"] for c in cells["es"]))
        result_text = compare_text("\n".join(c["text"] for c in cells["result"]))
        rows.append(
            {
                "start_ms": min(starts),
                "end_ms": max(ends),
                "start": _format_ms(min(starts)),
                "end": _format_ms(max(ends)),
                "cells": cells,
                "changed": es_text != result_text,
                "reason": None,
            }
        )
    rows.sort(key=lambda r: (r["start_ms"], r["end_ms"]))
    changed = sum(1 for row in rows if row["changed"])
    stats = {
        "rows": len(rows),
        "changed": changed,
        "unchanged": len(rows) - changed,
        "cues": {
            lane: len(cues_by_lane.get(lane) or []) for lane in LANES
        },
    }
    return {"rows": rows, "stats": stats}
