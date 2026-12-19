"""Align ES cues with EN/LAT witnesses and split them into correction blocks."""

from __future__ import annotations

from typing import Any

from lanes import group_lanes

DEFAULT_CORE_SIZE = 30
DEFAULT_CONTEXT = 4


def _join_witness(cells: list[dict]) -> str:
    parts = []
    for cell in cells:
        text = str(cell.get("text") or "").strip()
        if not text:
            continue
        parts.append(" / ".join(line.strip() for line in text.split("\n") if line.strip()))
    return " | ".join(parts)


def build_aligned_items(
    es_cues: list[Any],
    en_cues: list[Any],
    lat_cues: list[Any],
) -> tuple[list[dict], dict]:
    """Return one item per ES cue plus the grouped rows used for alignment."""
    grouped = group_lanes(
        {
            "en": list(en_cues or []),
            "lat": list(lat_cues or []),
            "es": list(es_cues or []),
        }
    )
    items: list[dict] = []
    for row_index, row in enumerate(grouped.get("rows") or []):
        cells = row.get("cells") or {}
        en_text = _join_witness(cells.get("en") or [])
        lat_text = _join_witness(cells.get("lat") or [])
        for cue in cells.get("es") or []:
            items.append(
                {
                    "id": int(cue.get("idx", -1)),
                    "row": row_index,
                    "start_ms": int(cue.get("start_ms") or 0),
                    "end_ms": int(cue.get("end_ms") or 0),
                    "style": str(cue.get("style") or ""),
                    "name": str(cue.get("name") or ""),
                    "raw": str(cue.get("raw") or ""),
                    "plain": str(cue.get("text") or ""),
                    "en": en_text,
                    "lat": lat_text,
                }
            )
    items.sort(key=lambda item: (item["start_ms"], item["end_ms"], item["id"]))
    return items, grouped


def make_blocks(
    items: list[dict],
    core_size: int = DEFAULT_CORE_SIZE,
    context: int = DEFAULT_CONTEXT,
) -> list[dict]:
    """Split aligned items into core blocks with read-only context around them."""
    core_size = max(1, int(core_size))
    context = max(0, int(context))
    blocks: list[dict] = []
    total = len(items)
    for core_start in range(0, total, core_size):
        core_end = min(total, core_start + core_size)
        ctx_start = max(0, core_start - context)
        ctx_end = min(total, core_end + context)
        block_items = []
        core_ids = set()
        for index in range(ctx_start, ctx_end):
            item = dict(items[index])
            target = core_start <= index < core_end
            item["target"] = target
            if target:
                core_ids.add(item["id"])
            block_items.append(item)
        blocks.append(
            {
                "index": len(blocks),
                "core_start": core_start,
                "core_end": core_end,
                "items": block_items,
                "core_ids": core_ids,
            }
        )
    return blocks
