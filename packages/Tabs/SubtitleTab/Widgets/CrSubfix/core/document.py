"""Clone .ass/.ssa/.srt subtitle files replacing only the text of changed cues."""

from __future__ import annotations

import os
import re

from subs import parse_ass, parse_srt


def read_subtitle_text(path: str) -> str:
    """Read a subtitle file and normalize CR/CRLF/CRCRLF artifacts to LF."""
    with open(path, "rb") as subtitle_file:
        raw = subtitle_file.read()
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("latin-1", errors="replace")
    return re.sub(r"\r+\n|\r", "\n", text)


class AssDocument:
    """Preserves every non-text byte of an ASS/SSA dialogue line."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.lines = text.splitlines()
        self.events: list[dict] = []
        self._parse()

    def _parse(self) -> None:
        in_events = False
        fmt: list[str] | None = None
        for line_index, line in enumerate(self.lines):
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                in_events = stripped.lower() == "[events]"
                continue
            if not in_events:
                continue
            if stripped.lower().startswith("format:"):
                fmt = [c.strip().lower() for c in stripped[len("format:") :].split(",")]
                continue
            if not stripped.lower().startswith("dialogue:"):
                continue
            cols = [
                "layer",
                "start",
                "end",
                "style",
                "name",
                "marginl",
                "marginr",
                "marginv",
                "effect",
                "text",
            ]
            if fmt and len(fmt) >= 10:
                cols = fmt
            colon = line.find(":")
            if colon < 0:
                continue
            prefix = line[: colon + 1]
            rest = line[colon + 1 :]
            lead = rest[: len(rest) - len(rest.lstrip())]
            body = rest.lstrip()
            parts = body.split(",", 9)
            while len(parts) < 10:
                parts.append("")
            try:
                text_index = cols.index("text")
            except ValueError:
                text_index = 9
            self.events.append(
                {
                    "line_index": line_index,
                    "prefix": prefix,
                    "lead": lead,
                    "parts": parts,
                    "text_index": text_index,
                }
            )

    def render(self, replacements: dict[int, str]) -> str:
        lines = list(self.lines)
        for cue_idx, new_text in replacements.items():
            if cue_idx < 0 or cue_idx >= len(self.events):
                raise IndexError(
                    f"ASS cue index {cue_idx} out of range (0..{len(self.events) - 1})"
                )
            event = self.events[cue_idx]
            parts = list(event["parts"])
            text_index = event["text_index"]
            if text_index >= len(parts):
                parts.extend([""] * (text_index + 1 - len(parts)))
            parts[text_index] = new_text
            lines[event["line_index"]] = (
                event["prefix"] + event["lead"] + ",".join(parts)
            )
        return "\n".join(lines) + ("\n" if self.text.endswith(("\n", "\r\n")) else "")


class SrtDocument:
    """SRT clone: only the text lines of changed cues are replaced."""

    def __init__(self, text: str) -> None:
        normalized = re.sub(r"\r+\n|\r", "\n", text)
        self.text = normalized
        parts = re.split(r"(\n\s*\n)", normalized)
        self.blocks = parts[0::2]
        self.separators = parts[1::2]
        self.cue_blocks: list[int] = []
        self.block_parts: list[dict] = []
        for block_index, block in enumerate(self.blocks):
            lines = block.split("\n")
            timing = None
            for i, line in enumerate(lines):
                if "-->" in line:
                    timing = i
                    break
            if timing is None:
                self.block_parts.append({"timing": None})
                continue
            self.block_parts.append(
                {
                    "timing": timing,
                    "head": lines[: timing + 1],
                    "trailing": block.endswith("\n"),
                }
            )
            self.cue_blocks.append(block_index)

    def render(self, replacements: dict[int, str]) -> str:
        blocks = list(self.blocks)
        for cue_idx, new_text in replacements.items():
            if cue_idx < 0 or cue_idx >= len(self.cue_blocks):
                raise IndexError(
                    f"SRT cue index {cue_idx} out of range (0..{len(self.cue_blocks) - 1})"
                )
            block_index = self.cue_blocks[cue_idx]
            head = self.block_parts[block_index]["head"]
            text = new_text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
            body_lines = [line.rstrip() for line in text.split("\n")]
            rebuilt = "\n".join([*head, *body_lines])
            if self.block_parts[block_index].get("trailing"):
                rebuilt += "\n"
            blocks[block_index] = rebuilt
        out = []
        for index, block in enumerate(blocks):
            out.append(block)
            if index < len(self.separators):
                out.append(self.separators[index])
        return "".join(out)


def _is_ass(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in (".ass", ".ssa")


def load_document(path: str):
    text = read_subtitle_text(path)
    if _is_ass(path):
        doc = AssDocument(text)
        parsed = parse_ass(text)
    else:
        doc = SrtDocument(text)
        parsed = parse_srt(text)
    if len(parsed) != len(doc.events if _is_ass(path) else doc.cue_blocks):
        raise ValueError(
            "Subtitle document parser mismatch: "
            f"{len(parsed)} parsed cues vs "
            f"{len(doc.events if _is_ass(path) else doc.cue_blocks)} events"
        )
    return doc


def build_subtitle(source_path: str, replacements: dict[int, str], dest_path: str) -> str:
    """Write a clone of source_path with replaced cue texts; return output path."""
    doc = load_document(source_path)
    text = doc.render(replacements)
    parent = os.path.dirname(os.path.abspath(dest_path))
    os.makedirs(parent, exist_ok=True)
    tmp = f"{dest_path}.{os.getpid()}.part"
    with open(tmp, "w", encoding="utf-8", newline="\n") as out_file:
        out_file.write(text)
    os.replace(tmp, dest_path)
    return dest_path
