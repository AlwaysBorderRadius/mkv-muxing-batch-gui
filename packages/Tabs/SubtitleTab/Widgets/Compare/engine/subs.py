"""Utilidades para leer subtitulos .ass/.ssa/.srt/.vtt sin dependencias externas."""

import os
import re

ASS_TAG_RE = re.compile(r"\{[^}]*\}")


def read_text_smart(path):
    """Lee un archivo de subtitulos probando varios encodings (los .ass de CR suelen ser utf-8)."""
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
    with open(path, "r", encoding="latin-1", errors="replace") as f:
        return f.read()


def ass_time_to_ms(s):
    s = s.strip()
    if not s:
        return 0
    # Drop trailing cue settings (e.g. VTT "align:start") before parsing.
    s = s.split(None, 1)[0]
    # Formatos: H:MM:SS.cc  H:MM:SS.mmm  MM:SS,mmm (srt)
    s = s.replace(",", ".")
    parts = s.split(":")
    try:
        if len(parts) == 3:
            h = int(parts[0])
            m = int(parts[1])
            sec = float(parts[2])
        elif len(parts) == 2:
            h = 0
            m = int(parts[0])
            sec = float(parts[1])
        else:
            return 0
    except ValueError:
        return 0
    return int(round((h * 3600 + m * 60 + sec) * 1000))


def format_ms(ms):
    if ms < 0:
        ms = 0
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    milli = ms % 1000
    return f"{h}:{m:02d}:{s:02d},{milli:03d}"


class Cue:
    __slots__ = ("idx", "start", "end", "style", "name", "raw")

    def __init__(self, idx, start, end, style="", name="", raw=""):
        self.idx = idx
        self.start = start
        self.end = end
        self.style = style
        self.name = name
        self.raw = raw

    @property
    def plain(self):
        t = ASS_TAG_RE.sub("", self.raw)
        t = t.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
        t = t.replace("\u00a0", " ")
        return t


def strip_tags(text):
    return ASS_TAG_RE.sub("", text)


def normalize_text(text, ignore_formatting=True, ignore_whitespace=False):
    """Normaliza el texto para comparar, al estilo SubtitleEdit."""
    t = text
    if ignore_formatting:
        t = ASS_TAG_RE.sub("", t)
        # etiquetas html / ass sueltas
        t = re.sub(r"</?[^>]+>", "", t)
        t = t.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    # saltos -> espacio para comparar por contenido
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    if ignore_whitespace:
        t = re.sub(r"\s+", " ", t).strip()
    else:
        t = t.strip()
    return t


def parse_ass(text):
    cues = []
    in_events = False
    fmt = None
    for line in text.splitlines():
        s = line.strip()
        # Las secciones pueden venir en cualquier orden y puede haber
        # secciones tras [Events] ([Fonts], [Graphics], Extradata...): no
        # abortar al verlas, solo marcar si estamos dentro de [Events].
        if s.startswith("[") and s.endswith("]"):
            in_events = s.lower() == "[events]"
            continue
        if not in_events:
            continue
        if s.lower().startswith("format:"):
            fmt = [c.strip().lower() for c in s[len("format:") :].split(",")]
            continue
        if s.lower().startswith("dialogue:"):
            body = s[len("dialogue:") :].lstrip()
            # Dialogue tiene 9 comas separando 10 campos (el texto puede tener comas)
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
            parts = body.split(",", 9)
            while len(parts) < 10:
                parts.append("")
            row = dict(zip(cols, parts))
            cues.append(
                Cue(
                    idx=len(cues),
                    start=ass_time_to_ms(row.get("start", "0:00:00.00")),
                    end=ass_time_to_ms(row.get("end", "0:00:00.00")),
                    style=row.get("style", ""),
                    name=row.get("name", ""),
                    raw=row.get("text", ""),
                )
            )
    return cues


def parse_srt(text):
    cues = []
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # quitar cabecera WEBVTT si la hay
    if text.lstrip().upper().startswith("WEBVTT"):
        text = re.sub(r"^WEBVTT.*\n", "", text.lstrip(), count=1)
    blocks = re.split(r"\n\s*\n", text)
    for b in blocks:
        lines = [l for l in b.split("\n") if l.strip() != ""]
        if not lines:
            continue
        # buscar linea de tiempos
        t_idx = None
        for i, l in enumerate(lines):
            if "-->" in l:
                t_idx = i
                break
        if t_idx is None:
            continue
        m = re.match(r"\s*(\S+)\s*-->\s*(\S+)", lines[t_idx])
        if not m:
            continue
        body = "\n".join(lines[t_idx + 1 :])
        cues.append(
            Cue(
                idx=len(cues),
                start=ass_time_to_ms(m.group(1)),
                end=ass_time_to_ms(m.group(2)),
                raw=body,
            )
        )
    return cues


def parse_sub_file(path):
    ext = os.path.splitext(path)[1].lower()
    text = read_text_smart(path)
    if ext in (".ass", ".ssa"):
        cues = parse_ass(text)
    else:
        cues = parse_srt(text)
    return cues
