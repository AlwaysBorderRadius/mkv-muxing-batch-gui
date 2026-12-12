import hashlib
import io
import json
import logging
import os
import re
import subprocess
import threading
import time
from collections import defaultdict
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.ttLib.ttCollection import TTCollection

from packages.Startup import GlobalFiles
from packages.Startup.GlobalFiles import (
    EmbeddedExtractedFolderPath,
    TrimmedFontsFolderPath,
)
from packages.Startup.PreDefined import ISO_639_2_LANGUAGES
from packages.Tabs.GlobalSetting import GlobalSetting

FONT_EXTENSIONS = {".ttf", ".otf", ".ttc", ".otc"}

COMMON_SYSTEM_FONT_NAMES = (
    "Arial",
    "Arial Black",
    "Arial Narrow",
    "Helvetica",
    "Helvetica Neue",
    "Times New Roman",
    "Times",
    "Courier New",
    "Courier",
    "Lucida Console",
    "Lucida Sans Unicode",
    "Calibri",
    "Cambria",
    "Candara",
    "Consolas",
    "Constantia",
    "Corbel",
    "Segoe UI",
    "Segoe Script",
    "Tahoma",
    "Verdana",
    "Georgia",
    "Trebuchet MS",
    "Impact",
    "Comic Sans MS",
    "Gill Sans",
    "Futura",
    "Palatino",
    "Garamond",
    "Book Antiqua",
    "Franklin Gothic",
    "MS Gothic",
    "MS PGothic",
    "MS UI Gothic",
    " Yu Gothic",
    "Yu Mincho",
    "Meiryo",
    "Hiragino Kaku Gothic",
    "Hiragino Mincho Pro",
    " Osaka",
    "Osaka-Mono",
    "Kyokasho",
    "Noto Sans",
    "Noto Serif",
    "Noto Sans CJK",
    "Noto Serif CJK",
    "Noto Sans JP",
    "Noto Serif JP",
    "Liberation Sans",
    "Liberation Serif",
    "Liberation Mono",
    "DejaVu Sans",
    "DejaVu Serif",
    "DejaVu Sans Mono",
    "Ubuntu",
    "Roboto",
    "Open Sans",
    "Lato",
    "Cantarell",
    "FreeSans",
    "FreeSerif",
    "FreeMono",
    "Symbol",
    "Wingdings",
    "Webdings",
    "Marlett",
)
BASE_CHARS = (
    "\n\r\t "
    + "0123456789"
    + "abcdefghijklmnopqrstuvwxyz"
    + "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    + ".,:;!?()[]{}'\"-/\\|&%$#@*+=^~`<>_"
    + "\u00a0\u3000\ufffd\u2018\u2019\u201c\u201d"
)
_LATIN_KEEP_RANGES = (
    (0x20, 0x7E),
    (0xA0, 0xFF),
    (0x100, 0x17F),
    (0x180, 0x24F),
    (0x1E00, 0x1EFF),
)
_FULL_LATIN_KEEP = frozenset(
    codepoint for low, high in _LATIN_KEEP_RANGES for codepoint in range(low, high + 1)
)
TRIM_CACHE_MAX_AGE_DAYS = 2

_STYLE_SECTION_RE = re.compile(r"^\s*\[(v3|v4|v4\+)\s+styles\]\s*$", re.IGNORECASE)
_EVENTS_SECTION_RE = re.compile(r"^\s*\[events\]\s*$", re.IGNORECASE)

# content hash -> set of normalized family names (bounded: one entry per font)
_family_cache = {}
# (content hash, chars key) -> trimmed file path (bounded: one per subset)
_trim_cache = {}
# absolute path -> (mtime, size, content hash) (LRU, see _PATH_CACHE_MAXSIZE)
_stat_cache = {}
# absolute path -> (mtime, used families, used codepoints, evidence) (LRU)
_subtitle_usage_cache = {}
# content hash -> True if the file name table contains "strp"
_strp_cache = {}
# content hash -> (identity key, display name, glyph count)
_identity_cache = {}
# absolute video path -> (mtime, attachments list, subtitle tracks list) (LRU)
_embedded_assets_cache = {}
_PATH_CACHE_MAXSIZE = 1024
_EMBEDDED_EXTRACT_LOCK = threading.Lock()
_LRU_LOCK = threading.Lock()
_trim_cache_loaded = False


def _lru_store(cache: dict, key, value, maxsize: int = _PATH_CACHE_MAXSIZE):
    """Insert keeping insertion order; evict oldest when over maxsize."""
    with _LRU_LOCK:
        if key in cache:
            del cache[key]
        cache[key] = value
        while len(cache) > maxsize:
            cache.pop(next(iter(cache)))


def _lru_touch(cache: dict, key):
    """Mark a hit as most-recently-used."""
    with _LRU_LOCK:
        try:
            value = cache.pop(key)
        except KeyError:
            return
        cache[key] = value


def clear_path_caches():
    """Drop every path-keyed cache (call when the attachment/subtitle/video
    folders change). Content-hash caches are kept: they stay valid."""
    _stat_cache.clear()
    _subtitle_usage_cache.clear()
    _embedded_assets_cache.clear()
    _trim_cache.clear()
    _embedded_subtitle_info_cache.clear()
    _SUBTITLE_TITLE_CACHE.clear()


def normalize_family_name(name) -> str:
    return re.sub(r"[\s\-_]+", "", str(name).replace("@", "", 1)).casefold()


_STYLE_SUFFIX_RE = re.compile(
    r"(?i)[\s\-_]+(extra[\s\-]?bold|semi[\s\-]?bold|ultra[\s\-]?bold|"
    r"small[\s\-]?caps|bold|italic|oblique|regular|roman|medium|light|thin|"
    r"black|book|heavy|hairline|display|rounded|outline|condensed|expanded|"
    r"narrow|caps|text)$"
)


def _strip_style_suffix(name) -> str:
    stripped = _STYLE_SUFFIX_RE.sub("", str(name)).strip()
    return stripped or str(name)


COMMON_SYSTEM_FONT_FAMILIES = frozenset(
    normalize_family_name(_strip_style_suffix(name)) for name in COMMON_SYSTEM_FONT_NAMES
)


def get_content_hash(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _get_font_data(path) -> bytes | None:
    try:
        stat = os.stat(path)
        cache_key = str(path)
        cached = _stat_cache.get(cache_key)
        if (
            cached is not None
            and cached[0] == stat.st_mtime
            and cached[1] == stat.st_size
        ):
            _lru_touch(_stat_cache, cache_key)
            return None, cached[2], None
        data = Path(path).read_bytes()
        content_hash = get_content_hash(data)
        _lru_store(_stat_cache, cache_key, (stat.st_mtime, stat.st_size, content_hash))
        return data, content_hash, None
    except Exception:
        return None, None, None


def _get_families_from_ttfont(font: TTFont) -> set[str]:
    families = set()
    try:
        for record in font["name"].names:
            if record.nameID in (1, 4, 16):
                try:
                    value = record.toUnicode()
                except Exception:
                    continue
                if value:
                    families.add(normalize_family_name(value))
    except Exception:
        pass
    return families


def _font_name_has_strp(path) -> bool:
    """Return True when any internal name record contains "strp" (a pre-stripped
    font marker added by some download tools)."""
    data, _, _ = _get_font_data(path)
    if data is None:
        try:
            data = Path(path).read_bytes()
        except Exception:
            return False
    try:
        font = TTFont(io.BytesIO(data), lazy=True)
        for record in font["name"].names:
            try:
                if "strp" in record.toUnicode().casefold():
                    return True
            except Exception:
                continue
    except Exception:
        return False
    return False


def _is_strp_marked_font(path, content_hash: str | None = None) -> bool:
    """True when a font file is pre-stripped (name table contains "strp").

    Lazily cached per content hash; never evaluates the parser unless the
    entry is missing (dict.setdefault would evaluate eagerly)."""
    if content_hash is not None and content_hash in _strp_cache:
        return _strp_cache[content_hash]
    marked = _font_name_has_strp(path)
    if content_hash is not None:
        _strp_cache[content_hash] = marked
    return marked


def _families_from_font_data(data: bytes) -> set[str]:
    families = set()
    try:
        if len(data) >= 4 and data[:4] == b"ttcf":
            collection = TTCollection(io.BytesIO(data), lazy=True)
            for font in collection.fonts:
                families.update(_get_families_from_ttfont(font))
        else:
            font = TTFont(io.BytesIO(data), lazy=True)
            families.update(_get_families_from_ttfont(font))
    except Exception:
        pass
    return families


def analyze_font_file(path) -> tuple[str | None, set[str]]:
    """Return (content hash, normalized families) reading the file at most once
    per (path, mtime, size)."""
    stat_tuple = _get_font_data(path)
    data, content_hash, cached_from_stat = stat_tuple
    if data is None:
        if content_hash is None:
            return None, set()
        # stat cache hit: families already cached for this content hash
        if content_hash in _family_cache:
            return content_hash, _family_cache[content_hash]
        try:
            data = Path(path).read_bytes()
        except Exception:
            return content_hash, _family_cache.get(content_hash, set())
    if content_hash in _family_cache:
        return content_hash, _family_cache[content_hash]
    families = _families_from_font_data(data)
    _family_cache[content_hash] = families
    return content_hash, families


def get_families_from_font_file(path) -> set[str]:
    _, families = analyze_font_file(path)
    return families


def _get_name_record(font: TTFont, name_id: int) -> str | None:
    try:
        for record in font["name"].names:
            if record.nameID == name_id:
                value = record.toUnicode()
                if value:
                    return value
    except Exception:
        pass
    return None


def _identity_from_font_data(data: bytes) -> tuple[str | None, str | None, int]:
    """Return (identity key, display name, glyph count) for font bytes. The key is a
    clean PostScript name (nameID 6) when available so that distinct binaries of the
    same logical font collapse; falling back to family+style. The display name is the
    human-friendly version shown in the analysis; glyphs picks the most complete file."""
    try:
        if len(data) >= 4 and data[:4] == b"ttcf":
            fonts = TTCollection(io.BytesIO(data), lazy=True).fonts
        else:
            fonts = [TTFont(io.BytesIO(data), lazy=True)]
    except Exception:
        return None, None, 0
    best = None
    for font in fonts:
        glyphs = 0
        try:
            glyphs = font["maxp"].numGlyphs
        except Exception:
            continue
        if best is None or glyphs > best[1]:
            best = (font, glyphs)
    if best is None:
        return None, None, 0
    font, glyphs = best
    psname = _get_name_record(font, 6)
    family = _get_name_record(font, 1) or _get_name_record(font, 16)
    style = _get_name_record(font, 2) or _get_name_record(font, 17)
    if psname:
        return psname.casefold(), psname, glyphs
    if family:
        return (
            normalize_family_name(family)
            + "|"
            + normalize_family_name(style or "regular"),
            (family + " " + style).strip() or family,
            glyphs,
        )
    return None, None, glyphs


def get_font_identity(path) -> tuple[str | None, str, int]:
    """Return (identity key, display name, glyph count) for a font file, cached per
    content hash. The key collapses distinct binaries of the same logical font so the
    mux/analysis can keep only the most complete copy."""
    stat_tuple = _get_font_data(path)
    data, content_hash, _ = stat_tuple
    if data is None:
        if content_hash is None:
            return None, str(Path(path).stem), 0
        if content_hash in _identity_cache:
            return _identity_cache[content_hash]
        try:
            data = Path(path).read_bytes()
        except Exception:
            return _identity_cache.get(content_hash, (None, str(Path(path).stem), 0))
    if content_hash in _identity_cache:
        return _identity_cache[content_hash]
    key, display, glyphs = _identity_from_font_data(data)
    if key is None:
        key = "hash:" + content_hash
        if display is None:
            display = str(Path(path).stem)
    identity = (key, display, glyphs)
    if content_hash is not None:
        _identity_cache[content_hash] = identity
    return identity


def is_font_file(path) -> bool:
    return Path(path).suffix.lower() in FONT_EXTENSIONS


def get_fonts_used_by_subtitle_files(subtitle_paths) -> tuple[set[str], set[int]]:
    """Return (normalized used families, used codepoints) for the subtitle files.

    A family is used when it belongs to a style referenced by at least one event
    (the event Style field or a {\\rName} reset) or when it appears in a {\\fn...}
    override. If a file has no parseable events, all of its styles count as used.
    Non ASS/SSA files are ignored; if no ASS/SSA file exists at all, an empty
    result is returned (meaning: do not filter)."""
    used_families = set()
    used_chars = set()
    found_ass = False
    for subtitle_path in subtitle_paths:
        if not subtitle_path:
            continue
        path = Path(subtitle_path)
        if path.suffix.lower() not in (".ass", ".ssa"):
            continue
        found_ass = True
        try:
            families, chars, _ = get_subtitle_font_usage(path)
        except Exception:
            families, chars = set(), set()
        used_families.update(families)
        used_chars.update(chars)
    if not found_ass:
        return set(), set()
    return used_families, used_chars


def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "utf-16-le"):
        try:
            return raw.decode(encoding)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _is_functional_font_name(name) -> bool:
    """True when an override font name is an ASS inline function block (e.g.
    '!util.rand.item(paint_fonts)!') instead of a real font family."""
    if "!" in name or "\\" in name:
        return True
    return re.search(r"\w+\.\w+\s*\(", name) is not None


def _parse_subtitle_file(path: Path) -> tuple[set[str], set[int], dict]:
    text = _read_text_file(path)
    styles = {}  # style name (raw) -> normalized font name
    family_display = {}  # normalized family -> first original spelling
    used_families = set()
    used_chars = set()
    style_referenced = set()
    in_styles = False
    in_events = False
    style_format: list[str] = []
    event_format: list[str] = []
    events_count = 0
    tag_re = re.compile(r"\{([^{}]*)\}")
    family_style_lines: dict[str, dict[str, int]] = defaultdict(dict)
    family_fn_count: dict[str, int] = defaultdict(int)
    family_reset_count: dict[str, dict[str, int]] = defaultdict(dict)
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("["):
            in_styles = bool(_STYLE_SECTION_RE.match(line))
            in_events = bool(_EVENTS_SECTION_RE.match(line))
            continue
        if in_styles:
            if stripped.startswith("Format:"):
                style_format = [item.strip() for item in stripped[7:].split(",")]
            elif stripped.startswith("Style:"):
                parts = stripped[6:].split(",")
                if len(parts) < 2:
                    continue
                style_name = parts[0].strip()
                font_index = 1
                if style_format and "Fontname" in style_format:
                    font_index = style_format.index("Fontname")
                if font_index >= len(parts):
                    continue
                raw_font_name = parts[font_index].strip()
                normalized = normalize_family_name(raw_font_name)
                styles[style_name] = normalized
                if normalized:
                    family_display.setdefault(normalized, raw_font_name)
            continue
        if in_events:
            if stripped.startswith("Format:"):
                event_format = [item.strip() for item in stripped[7:].split(",")]
                continue
            if not (stripped.startswith("Dialogue:") or stripped.startswith("Comment:")):
                continue
            is_dialogue = stripped.startswith("Dialogue:")
            events_count += 1
            fields = stripped.split(",")
            if len(fields) < 9:
                continue
            style_index = 3
            text_index = 9
            if event_format:
                style_index = (
                    event_format.index("Style") if "Style" in event_format else 3
                )
                text_index = len(event_format) - 1
            if style_index >= len(fields):
                continue
            style_name = fields[style_index].strip()
            if style_name:
                style_referenced.add(style_name)
            text_content = ",".join(fields[text_index:])
            line_families = set()
            if style_name and style_name in styles:
                line_families.add(styles[style_name])
            tags = tag_re.findall(text_content)
            for tag in tags:
                for element in tag.split("\\"):
                    if element.startswith("fn"):
                        family_name = element[2:].strip()
                        if (
                            family_name
                            and family_name not in ("0", "0.0")
                            and not _is_functional_font_name(family_name)
                        ):
                            normalized = normalize_family_name(family_name)
                            used_families.add(normalized)
                            family_fn_count[normalized] += 1
                            line_families.add(normalized)
                            family_display.setdefault(normalized, family_name)
                    elif element.startswith("r") and len(element) > 1:
                        reset_name = element[1:].strip()
                        if reset_name:
                            style_referenced.add(reset_name)
                            if reset_name in styles:
                                family = styles[reset_name]
                                line_families.add(family)
                                if is_dialogue:
                                    reset_counts = family_reset_count[family]
                                    reset_counts[reset_name] = (
                                        reset_counts.get(reset_name, 0) + 1
                                    )
            visible_text = tag_re.sub("", text_content)
            for character in visible_text:
                used_chars.add(ord(character))
            if is_dialogue:
                if style_name and style_name in styles:
                    family = styles[style_name]
                    style_counts = family_style_lines[family]
                    style_counts[style_name] = style_counts.get(style_name, 0) + 1
    for style_name, font_name in styles.items():
        if not font_name:
            continue
        if style_name in style_referenced:
            used_families.add(font_name)
    fallback_used = not used_families and styles and events_count == 0
    if fallback_used:
        for style_name, font_name in styles.items():
            if font_name:
                used_families.add(font_name)
    evidence = {}
    for family in used_families:
        style_counts = family_style_lines.get(family)
        reset_counts = family_reset_count.get(family)
        evidence[family] = {
            "display": family_display.get(family, family),
            "styles": dict(style_counts) if style_counts else None,
            "fn_count": family_fn_count.get(family, 0),
            "resets": dict(reset_counts) if reset_counts else None,
            "fallback": fallback_used,
        }
    return used_families, used_chars, evidence


def get_subtitle_font_usage(path) -> tuple[set[str], set[int], dict]:
    """Return (used families, used codepoints, per-family evidence), caching the
    result per (path, mtime) so repeated calls across tabs/dialogs are cheap."""
    cache_key = str(path)
    try:
        stat = os.stat(path)
    except Exception:
        stat = None
    cached = _subtitle_usage_cache.get(cache_key)
    if cached is not None and stat is not None:
        if cached[0] == stat.st_mtime and cached[1] == stat.st_size:
            _lru_touch(_subtitle_usage_cache, cache_key)
            return cached[2], cached[3], cached[4]
    try:
        families, chars, evidence = _parse_subtitle_file(Path(path))
    except Exception:
        return set(), set(), {}
    if stat is not None:
        _lru_store(
            _subtitle_usage_cache,
            cache_key,
            (
                stat.st_mtime,
                stat.st_size,
                families,
                chars,
                evidence,
            ),
        )
    return families, chars, evidence


def get_families_in_attachments(attachment_paths) -> set[str]:
    """Union of normalized family names across all font files in the attachment
    list (uses the shared content-hash family cache)."""
    families = set()
    for attachment_path in attachment_paths:
        if not attachment_path:
            continue
        path = Path(attachment_path)
        if not is_font_file(path):
            continue
        _, file_families = analyze_font_file(path)
        families.update(file_families)
    return families


def get_episode_subtitle_groups(row_id: int) -> list[tuple[int, str]]:
    """Subtitle groups (tab_index, absolute path) present in the given episode row
    across all subtitle tabs. Shared by the mux pipeline and the analysis dialog so
    the preview always matches what the mux will do."""
    groups = []
    for (
        tab_index,
        subtitle_list,
    ) in GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.items():
        if len(subtitle_list) > row_id and subtitle_list[row_id]:
            groups.append((tab_index, str(subtitle_list[row_id])))
    return groups


def get_episode_subtitle_paths(row_id: int) -> list[str]:
    return [path for _, path in get_episode_subtitle_groups(row_id)]


_SUBTITLE_ATTACHMENT_CODEC_IDS = {"S_TEXT/ASS", "S_SSA/ASS", "S_TEXT/SSA"}


def get_surviving_embedded_subtitle_track_ids(json_info) -> set[str]:
    """Track ids of the ASS/SSA subtitle tracks inside the input MKV that will
    survive the job, mirroring setup_which_old_subtitles_to_keep."""

    def get_codec_id(track) -> str | None:
        return track.get("codec_id") or track.get("properties", {}).get("codec_id")

    subtitle_tracks = [
        track
        for track in json_info.get("tracks", [])
        if track.get("type") == "subtitles"
        and get_codec_id(track) in _SUBTITLE_ATTACHMENT_CODEC_IDS
    ]
    if not subtitle_tracks:
        return set()
    all_ids = {str(track["id"]) for track in subtitle_tracks}
    if GlobalSetting.VIDEO_SOURCE_MKV_ONLY and GlobalSetting.USE_MKVPROPEDIT:
        return all_ids
    if GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_ENABLED:
        if (
            len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_LANGUAGES) == 0
            and len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_IDS) == 0
            and len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_NAMES) == 0
        ):
            return set()
        only_keep_those = set(
            GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_IDS
        )
        for (
            track_name
        ) in GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_NAMES:
            for subtitle_track in subtitle_tracks:
                if subtitle_track.get("properties", {}).get("track_name") == track_name:
                    only_keep_those.add(str(subtitle_track["id"]))
        for (
            language
        ) in GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_LANGUAGES:
            only_keep_those.add(ISO_639_2_LANGUAGES.get(language, language))
        if not only_keep_those:
            return set()
        return {
            str(track["id"])
            for track in subtitle_tracks
            if str(track["id"]) in only_keep_those
            or track.get("properties", {}).get("language") in only_keep_those
        }
    if GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_DELETED_ACTIVATED:
        surviving = set()
        for track_id in GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING:
            bulk_track = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING[track_id]
            if not bulk_track.is_enabled:
                continue
            if not any(
                str(subtitle_track["id"]) == str(bulk_track.id)
                for subtitle_track in subtitle_tracks
            ):
                continue
            surviving.add(str(bulk_track.id))
        return surviving
    return all_ids


_embedded_subtitle_info_cache: dict[str, dict] = {}


def _cache_embedded_track_info(json_info, track_entries) -> None:
    """Remember the MKV metadata (track name, language, number, flags) of every
    extracted ASS/SSA track, keyed by the extracted file path, so the Fonts Analysis
    dialog can label each group with the name the track will keep in the output."""
    by_id = {str(track.get("id")): track for track in json_info.get("tracks", [])}
    for track_id, output_path in track_entries:
        track = by_id.get(str(track_id))
        if track is None:
            _embedded_subtitle_info_cache.pop(str(output_path), None)
            continue
        properties = track.get("properties") or {}
        _embedded_subtitle_info_cache[str(output_path)] = {
            "id": str(track_id),
            "name": str(properties.get("track_name") or "").strip(),
            "language": str(properties.get("language") or "").strip(),
            "number": properties.get("number", track.get("number")),
            "default": bool(properties.get("default_track")),
            "forced": bool(properties.get("forced_track")),
        }


def get_embedded_subtitle_track_info(subtitle_path) -> dict:
    """Metadata of an extracted embedded subtitle track as reported by mkvmerge
    (track name, language, number, default/forced). Empty when unknown."""
    return _embedded_subtitle_info_cache.get(str(subtitle_path), {})


_SUBTITLE_TITLE_CACHE: dict[str, tuple] = {}
_SUBTITLE_TITLE_RE = re.compile(r"^Title\s*:\s*(.*)$", re.IGNORECASE)


def get_subtitle_title(path) -> str:
    """`Title:` of the ASS/SSA [Script Info] section, cached per (path, mtime).
    Only the header of the file is read, since the title lives there."""
    cache_key = str(path)
    try:
        stat = os.stat(cache_key)
        stamp = (stat.st_mtime, stat.st_size)
    except Exception:
        return ""
    cached = _SUBTITLE_TITLE_CACHE.get(cache_key)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    title = ""
    try:
        with open(cache_key, "rb") as subtitle_file:
            head = subtitle_file.read(65536)
        if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
            text = head.decode("utf-16", errors="replace")
        else:
            text = head.decode("utf-8-sig", errors="replace")
        in_script_info = False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("["):
                in_script_info = stripped.lower().startswith("[script info")
                continue
            if not in_script_info:
                continue
            match = _SUBTITLE_TITLE_RE.match(stripped)
            if match:
                title = match.group(1).strip()
                break
    except Exception:
        title = ""
    _SUBTITLE_TITLE_CACHE[cache_key] = (stamp, title)
    return title


def extract_embedded_assets(video_path) -> tuple[list[Path], list[Path]]:
    """Extract the attachments and the surviving ASS/SSA subtitle tracks of an MKV
    into the EmbeddedExtractedFolder, returning (attachments, subtitle tracks).
    Results are cached per (path, mtime, size) so repeated calls are cheap.
    The lock only guards cache check + store; the mkvmerge/mkvextract
    subprocesses run outside it so concurrent callers are not serialized."""
    video_path = Path(video_path)
    try:
        stat = video_path.stat()
    except Exception as error:
        logging.warning("Cannot stat video for embedded extraction %s: %s", video_path, error)
        return [], []
    cache_key = str(video_path)
    with _EMBEDDED_EXTRACT_LOCK:
        cached = _embedded_assets_cache.get(cache_key)
        if (
            cached is not None
            and cached[0] == stat.st_mtime
            and cached[1] == stat.st_size
        ):
            _lru_touch(_embedded_assets_cache, cache_key)
            return list(cached[2]), list(cached[3])
    try:
        command = [
            str(GlobalFiles.MKVMERGE_PATH),
            "-J",
            str(video_path),
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            env=GlobalFiles.ENVIRONMENT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        json_info = json.loads(result.stdout)
    except Exception as error:
        logging.warning("mkvmerge -J failed for %s: %s", video_path, error)
        return [], []
    video_hash = hashlib.sha1(str(video_path).encode("utf-8")).hexdigest()[:12]

    attachment_entries = []
    for attachment in json_info.get("attachments", []):
        attachment_id = attachment.get("id")
        file_name = str(attachment.get("file_name", "attachment"))
        if file_name.startswith(".") or "/" in file_name or "\\" in file_name:
            file_name = f"attachment_{attachment_id}"
        output_path = (
            EmbeddedExtractedFolderPath / f"{video_hash}_a{attachment_id}_{file_name}"
        )
        attachment_entries.append((attachment_id, output_path))
    missing_attachments = [
        (attachment_id, output_path)
        for attachment_id, output_path in attachment_entries
        if not output_path.exists() or output_path.stat().st_size == 0
    ]
    if missing_attachments:
        try:
            extract_command = [
                str(GlobalFiles.MKVEXTRACT_PATH),
                str(video_path),
                "attachments",
            ]
            extract_command.extend(
                f"{attachment_id}:{output_path}"
                for attachment_id, output_path in missing_attachments
            )
            subprocess.run(
                extract_command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=GlobalFiles.ENVIRONMENT,
                timeout=240,
                check=False,
            )
        except Exception as error:
            logging.warning(
                "mkvextract attachments failed for %s: %s", video_path, error
            )
    attachments = []
    for attachment_id, output_path in attachment_entries:
        if output_path.exists() and output_path.stat().st_size > 0:
            attachments.append(output_path)

    surviving_ids = get_surviving_embedded_subtitle_track_ids(json_info)
    track_entries = []
    for track_id in surviving_ids:
        output_path = (
            EmbeddedExtractedFolderPath
            / f"{video_hash}_t{track_id}_{video_path.stem}.ass"
        )
        track_entries.append((track_id, output_path))
    _cache_embedded_track_info(json_info, track_entries)
    missing_tracks = [
        (track_id, output_path)
        for track_id, output_path in track_entries
        if not output_path.exists() or output_path.stat().st_size == 0
    ]
    if missing_tracks:
        try:
            extract_command = [
                str(GlobalFiles.MKVEXTRACT_PATH),
                str(video_path),
                "tracks",
            ]
            extract_command.extend(
                f"{track_id}:{output_path}"
                for track_id, output_path in missing_tracks
            )
            subprocess.run(
                extract_command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=GlobalFiles.ENVIRONMENT,
                timeout=240,
                check=False,
            )
        except Exception as error:
            logging.warning(
                "mkvextract tracks failed for %s: %s", video_path, error
            )
    subtitle_tracks = []
    for track_id, output_path in track_entries:
        if output_path.exists() and output_path.stat().st_size > 0:
            subtitle_tracks.append(output_path)
    with _EMBEDDED_EXTRACT_LOCK:
        _lru_store(
            _embedded_assets_cache,
            cache_key,
            (stat.st_mtime, stat.st_size, attachments, subtitle_tracks),
        )
    return list(attachments), list(subtitle_tracks)


def get_mkv_attachments_paths_for_analysis(video_path) -> list[Path]:
    """Attachments embedded in a single MKV (extracted on demand)."""
    attachments, _ = extract_embedded_assets(video_path)
    return attachments


def clean_old_embedded_assets(max_age_days: int | None = None):
    """Delete extracted embedded assets older than the retention.

    Called once at application startup (see main.py). They are cheap to
    re-extract and the MKV files are usually stable."""
    if max_age_days is None:
        max_age_days = _font_cache_max_age_days()
    try:
        cutoff = time.time() - max_age_days * 24 * 60 * 60
        for entry in EmbeddedExtractedFolderPath.iterdir():
            try:
                if entry.is_file() and entry.stat().st_mtime < cutoff:
                    entry.unlink(missing_ok=True)
            except Exception:
                continue
    except Exception as error:
        logging.warning("Embedded assets startup cleanup failed: %s", error)


def is_common_system_font(family_name) -> bool:
    return (
        normalize_family_name(_strip_style_suffix(family_name))
        in COMMON_SYSTEM_FONT_FAMILIES
    )


def analyze_subtitle_groups(attachment_paths, subtitle_groups) -> dict:
    """Build the per-group analysis shown by the Fonts Analysis dialog: families,
    evidence and status of each used family vs. the attached fonts."""
    hash_groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    content_paths: dict[str, Path] = {}
    for attachment_path in attachment_paths:
        if not attachment_path:
            continue
        path = Path(attachment_path)
        if not is_font_file(path):
            continue
        content_hash, file_families = analyze_font_file(path)
        hash_key = content_hash or f"none:{path.name}"
        if content_hash is not None:
            content_paths.setdefault(content_hash, path)
        for family in file_families:
            hash_groups[family][hash_key].append(path.name)
    family_files: dict[str, list[dict]] = {}
    for family, by_hash in hash_groups.items():
        identities = {
            content_hash: (
                get_font_identity(content_paths.get(content_hash))
                if content_hash in content_paths
                else (None, None, 0)
            )
            for content_hash in by_hash
        }
        buckets: dict[str, list[str]] = {}
        for content_hash in by_hash:
            key = identities[content_hash][0] or content_hash
            buckets.setdefault(key, []).append(content_hash)
        items = []
        for group in buckets.values():
            winner = max(
                group,
                key=lambda content_hash: (
                    identities[content_hash][2],
                    sorted(by_hash[content_hash])[0],
                ),
            )
            _, display, _ = identities[winner]
            names = by_hash[winner]
            first_name = sorted(names)[0]
            items.append(
                {
                    "file": first_name,
                    "display": display or first_name,
                    "repeats": len(names),
                }
            )
        family_files[family] = sorted(items, key=lambda item: item["file"])
    attachment_families = set(family_files)
    groups = []
    used_union = set()
    for tab_index, path in subtitle_groups:
        families, chars, evidence = get_subtitle_font_usage(path)
        used_union.update(families)
        groups.append(
            {
                "tab_index": tab_index,
                "path": str(path),
                "families": families,
                "chars": chars,
                "evidence": evidence,
            }
        )
    missing = sorted(
        (family for family in used_union if family not in attachment_families)
    )
    missing_custom = sorted(
        (family for family in missing if not is_common_system_font(family))
    )
    missing_system = sorted(
        (family for family in missing if is_common_system_font(family))
    )
    family_display = {}
    for group in groups:
        evidence = group.get("evidence", {})
        for family_key, family_evidence in evidence.items():
            display = family_evidence.get("display")
            if display:
                family_display.setdefault(family_key, display)
    return {
        "groups": groups,
        "used_union": used_union,
        "attachment_families": attachment_families,
        "family_files": family_files,
        "missing_custom": missing_custom,
        "missing_system": missing_system,
        "family_display": family_display,
    }


def dedupe_attachments(files) -> list[str]:
    """Keep one representative per identical font content and one per logical font
    (same PostScript name / family+style), preferring the most complete copy (most
    glyphs). Shared by the mux filter and the analysis preview so they always match.
    Non font files are kept. Returns normalized str paths."""
    seen_hash = set()
    result: list[Path] = []
    for file_path in files:
        path = Path(file_path)
        if not is_font_file(path):
            result.append(path)
            continue
        content_hash, _ = analyze_font_file(path)
        if content_hash is None:
            result.append(path)
            continue
        if content_hash in seen_hash:
            continue
        seen_hash.add(content_hash)
        result.append(path)
    if len(result) < 2:
        return [str(path) for path in result]
    candidates: dict[str, tuple[Path, int]] = {}
    identity: dict[Path, tuple[str | None, int]] = {}
    for path in result:
        _, key, glyphs = get_font_identity(path)
        identity[path] = (key, glyphs)
        if key is None:
            continue
        previous = candidates.get(key)
        if previous is None or glyphs > previous[1]:
            candidates[key] = (path, glyphs)
    final = []
    for path in result:
        key, _ = identity.get(path, (None, 0))
        if key is not None and key in candidates:
            if candidates[key][0] != path:
                continue
        final.append(path)
    return [str(path) for path in final]


def _trim_output_dir(content_hash: str, chars_key: str) -> Path:
    return TrimmedFontsFolderPath / f"{content_hash}_{chars_key}"


def _load_trim_cache():
    global _trim_cache_loaded
    if _trim_cache_loaded:
        return
    _trim_cache_loaded = True
    try:
        for folder in TrimmedFontsFolderPath.iterdir():
            if not folder.is_dir():
                continue
            try:
                content_hash, chars_key = folder.name.rsplit("_", 1)
            except ValueError:
                continue
            if len(content_hash) != 40:
                continue
            for file_path in folder.iterdir():
                if file_path.is_file():
                    _trim_cache[(content_hash, chars_key)] = file_path
                    break
    except Exception:
        pass


def trim_font_file(path, chars: set[int]) -> Path:
    """Return a subsetted font (with the original base name) that renders the given
    characters. Falls back to the original file on any failure or if the result
    would not be smaller."""
    p = Path(path)
    content_hash, _ = analyze_font_file(path)
    if content_hash is None:
        return p
    if _is_strp_marked_font(path, content_hash):
        return p
    if p.suffix.lower() in (".ttc", ".otc"):
        return p
    keep_chars = chars | _FULL_LATIN_KEEP
    chars_key = hashlib.sha1(
        "".join(chr(codepoint) for codepoint in sorted(keep_chars)).encode("utf-8")
    ).hexdigest()[:16]
    _load_trim_cache()
    cache_key = (content_hash, chars_key)
    if cache_key in _trim_cache:
        _lru_touch(_trim_cache, cache_key)
        cached_path = _trim_cache[cache_key]
        if cached_path.exists() and cached_path.stat().st_size > 0:
            return cached_path
    output_folder = _trim_output_dir(content_hash, chars_key)
    output_path = output_folder / Path(path).name
    try:
        data = Path(path).read_bytes()
        font = TTFont(io.BytesIO(data), lazy=True)
        if "fvar" in font:
            return Path(path)
        options = subset.Options()
        options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 14, 16, 17]
        options.name_languages = ["*"]
        options.layout_features = ["*"]
        options.ignore_missing_unicodes = True
        options.notdef_glyph = True
        options.notdef_outline = True
        text = BASE_CHARS + "".join(chr(codepoint) for codepoint in sorted(keep_chars))
        subsetter = subset.Subsetter(options=options)
        subsetter.populate(text=text)
        subsetter.subset(font)
        output_folder.mkdir(parents=True, exist_ok=True)
        subset.save_font(font, str(output_path), options)
        if output_path.stat().st_size >= Path(path).stat().st_size:
            output_path.unlink(missing_ok=True)
            return Path(path)
        _lru_store(_trim_cache, cache_key, output_path, maxsize=512)
        return output_path
    except Exception:
        if output_path.exists():
            output_path.unlink(missing_ok=True)
        return Path(path)


def filter_and_trim_attachments(
    attachment_paths,
    subtitle_paths,
    filter_unused_fonts: bool,
    trim_glyphs: bool,
) -> list[str]:
    """Hito 1 for one job row: dedupe identical fonts, keep only used families and
    optionally trim each kept font to the characters the subtitles really use.
    Trimming only applies when filtering by used families is also active.
    Returns normalized str paths."""
    if trim_glyphs and not filter_unused_fonts:
        trim_glyphs = False
    attachments = [str(path) for path in attachment_paths]
    if not attachments or not (filter_unused_fonts or trim_glyphs):
        return attachments
    used_families, used_chars = get_fonts_used_by_subtitle_files(subtitle_paths)
    if not used_families:
        return attachments
    files = dedupe_attachments(attachments)
    if filter_unused_fonts:
        selected = []
        for file_path in files:
            if not is_font_file(file_path):
                selected.append(file_path)
                continue
            _, families = analyze_font_file(file_path)
            if not families:
                selected.append(file_path)
                continue
            if families & used_families:
                selected.append(file_path)
        files = selected
    if trim_glyphs:
        files = [str(trim_font_file(file_path, used_chars)) for file_path in files]
    return files


def _font_cache_max_age_days() -> int:
    """Persisted retention, fallback to hardcoded default before settings load."""
    try:
        from packages.Startup.Options import Options

        return max(1, int(Options.Font_Cache_Max_Age_Days))
    except Exception:
        return TRIM_CACHE_MAX_AGE_DAYS


def cleanup_old_trimmed_fonts(max_age_days: int | None = None):
    """Delete trimmed font files older than the retention.

    Called once at application startup (see main.py). They are cheap to
    rebuild. Directory mtimes are not reliable (a new file inside bumps
    the dir mtime), so per-file mtimes decide; empty dirs are removed
    afterwards."""
    if max_age_days is None:
        max_age_days = _font_cache_max_age_days()
    try:
        cutoff = time.time() - max_age_days * 24 * 60 * 60
        if not TrimmedFontsFolderPath.exists():
            return
        for entry in TrimmedFontsFolderPath.iterdir():
            try:
                if entry.is_file():
                    if entry.stat().st_mtime < cutoff:
                        entry.unlink(missing_ok=True)
                elif entry.is_dir():
                    for file_path in entry.iterdir():
                        try:
                            if (
                                file_path.is_file()
                                and file_path.stat().st_mtime < cutoff
                            ):
                                file_path.unlink(missing_ok=True)
                        except Exception:
                            continue
                    try:
                        if not any(entry.iterdir()):
                            entry.rmdir()
                    except Exception:
                        pass
            except Exception:
                continue
    except Exception as error:
        logging.warning("Trimmed fonts startup cleanup failed: %s", error)


def cleanup_old_font_caches(max_age_days: int | None = None) -> None:
    """Delete font-analysis disk caches older than the retention.

    Called once at application startup (see main.py). Both callees scan
    their folder (iterdir + stat) and delete only entries whose own mtime
    is past the cutoff; in-memory entries pointing to deleted files are
    still safe because callers revalidate exists()/size before reuse."""
    if max_age_days is None:
        max_age_days = _font_cache_max_age_days()
    cleanup_old_trimmed_fonts(max_age_days)
    clean_old_embedded_assets(max_age_days)
