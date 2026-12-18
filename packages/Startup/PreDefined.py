# ALL CONSTANTS HERE
import json
from typing import Any

from packages.Startup.GlobalFiles import LanguagesFilePath
from packages.Startup.I18n import tr


def generate_track_ids(max):
    res = []
    for i in range(max):
        id = i + 1
        if id < 10:
            id = "0" + str(id)
        else:
            id = str(id)
        res.append("Track " + id)
    return res


ISO_639_2_LANGUAGES = {}


def generate_languages_tracks():
    global ISO_639_2_LANGUAGES
    with open(LanguagesFilePath, "r", encoding="UTF-8") as setting_file:
        ISO_639_2_LANGUAGES = json.load(setting_file)


tracks_list = generate_track_ids(10)
generate_languages_tracks()
ISO_639_2_SYMBOLS = {v: k for k, v in ISO_639_2_LANGUAGES.items()}

# Aliases for language codes reported by mkvmerge in `language` / `language_ietf`
# (mkvmerge >= 40 defaults to IETF BCP 47 like es-ES/es-419 while keeping
# backward compatibility with ISO 639-2/B like spa/fre/ger). Keys are alias
# codes, values are codes as stored in the JSON above; lookup is
# case-insensitive. Targets must exist in the JSON (missing ones are skipped).
LANGUAGE_CODE_ALIASES = {
    "es": "spa",  # generic Spanish (ISO 639-1) -> Spanish
    "spa-es": "es-ES",  # extended-subtag form -> canonical BCP 47
    "spa-419": "es-419",  # form written by previous versions -> canonical
    "en": "eng",
    "fr": "fre",
    "de": "ger",
    "it": "ita",
    "pt": "por",
    "nl": "dut",
    "ru": "rus",
    "ja": "jpn",
    "zh": "chi",
    "ar": "ara",
    "hi": "hin",
    "ko": "kor",
    "tr": "tur",
    "pl": "pol",
    "cs": "cze",
    "sk": "slo",
    "hu": "hun",
    "el": "gre",
    "he": "heb",
    "th": "tha",
    "vi": "vie",
    "sv": "swe",
    "da": "dan",
    "no": "nor",
    "fi": "fin",
    "ro": "rum",
    "uk": "ukr",
    "ca": "cat",
    "eu": "baq",
    "gl": "glg",
    "hr": "hrv",
    "sr": "srp",
    "sl": "slv",
    "bg": "bul",
    "sq": "alb",
    "fa": "per",
    "ur": "urd",
    "bn": "ben",
    "ta": "tam",
    "te": "tel",
    "id": "ind",
    "ms": "may",
    "tl": "tgl",
    "sw": "swa",
    "am": "amh",
    "ha": "hau",
    "yo": "yor",
    "ig": "ibo",
    "zu": "zul",
    "af": "afr",
    "et": "est",
    "lv": "lav",
    "lt": "lit",
    "mt": "mlt",
    "ga": "gle",
    "cy": "wel",
    "br": "bre",
    "yi": "yid",
}


def _build_language_code_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for display, code in ISO_639_2_LANGUAGES.items():
        lookup[str(code).lower()] = display
    for alias, canonical in LANGUAGE_CODE_ALIASES.items():
        display = ISO_639_2_SYMBOLS.get(canonical)
        if display is not None:
            lookup[alias.lower()] = display
    return lookup


LANGUAGE_CODE_LOOKUP = _build_language_code_lookup()


def language_code_to_display(code: str) -> str:
    """Map a raw language code (ISO 639-2 or BCP 47) to its display name.

    Returns "Undetermined" when the code is unknown so callers can show it
    as-is instead of silently normalizing it.
    """
    if code is None:
        return "Undetermined"
    return LANGUAGE_CODE_LOOKUP.get(str(code).lower(), "Undetermined")


def display_or_raw(code: str) -> str:
    """Return the display name for a raw code, or the raw code itself when
    unknown. The known "Undetermined"/und code keeps its display name."""
    if code is None or str(code) == "":
        return "Undetermined"
    display = language_code_to_display(code)
    if display == "Undetermined" and str(code or "").lower() != "und":
        return str(code)
    return display


def canonical_language_code(code: str) -> str:
    """Return the canonical (lowercased, alias-resolved) form of a code so
    equivalent codes (es/spa, es-ES/spa-ES, en/eng) compare equal."""
    lowered = str(code or "").lower()
    return str(LANGUAGE_CODE_ALIASES.get(lowered, lowered)).lower()


def language_codes_match(first: str, second: str) -> bool:
    """Check two language codes for equality after canonicalization."""
    return canonical_language_code(first) == canonical_language_code(second)


def language_display_to_code(display: str, fallback_raw: str = "") -> str:
    """Map a display name back to its language code.

    Falls back to `fallback_raw` (usually the raw code) when the display
    name is unknown, so unknown codes round-trip instead of raising KeyError.
    """
    if display in ISO_639_2_LANGUAGES:
        return ISO_639_2_LANGUAGES[display]
    if fallback_raw:
        return fallback_raw
    return str(display)


def effective_track_language(properties: dict[str, Any]) -> str:
    """Return the effective language code of a mkvmerge -J track.

    Prefers the IETF BCP 47 `language_ietf` element when present, falling
    back to the legacy `language` element.
    """
    return properties.get("language_ietf") or properties.get("language") or "und"


AllVideosExtensions = [
    "MKV",
    "AVI",
    "MP4",
    "M4V",
    "MOV",
    "MPEG",
    "TS",
    "OGG",
    "OGM",
    "H264",
    "H265",
    "WEBM",
    "WMV",
    "IVF",
    "M2TS",
    "VOB",
]
AllSubtitlesExtensions = ["ASS", "SRT", "SSA", "SUP", "PGS", "MKS", "VTT", "SUB"]
AllAudiosExtensions = [
    "AAC",
    "AC3",
    "FLAC",
    "EAC3",
    "MKA",
    "M4A",
    "MP3",
    "DTS",
    "DTSMA",
    "THD",
    "WAV",
    "OGG",
    "OPUS",
]
AllVideosLanguages = list(ISO_639_2_LANGUAGES.keys())
AllSubtitlesLanguages = list(ISO_639_2_LANGUAGES.keys())
AllAudiosLanguages = list(ISO_639_2_LANGUAGES.keys())
AllChapterExtensions = ["XML"]
AllSubtitlesTracks = ["---Tracks---"]
AllSubtitlesTracks.extend(tracks_list)
AllSubtitlesTracks.append("---Languages---")
AllSubtitlesTracks.extend(list(ISO_639_2_LANGUAGES.keys()))
AllAudiosTracks = AllSubtitlesTracks
AllVideoDefaultDurationFPSLanguages = [
    "Default",
    "24p",
    "25p",
    "30p",
    "48p",
    "50i",
    "50p",
    "60i",
    "60p",
    "24000/1001p",
    "30000/1001p",
    "48000/1001p",
    "60000/1001i",
    "60000/1001p",
]
GitHubRepoUrlTag = (
    '<a href="https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui">'
    + tr("Our Home Page")
    + "</a> "
)
GPLV2UrlTag = '<a href="http://www.gnu.org/licenses/old-licenses/gpl-2.0.html">GPLv2</a>'
GitHubIssuesUrlTag = (
    '<a href="https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/issues">'
    + tr("issues page")
    + "</a>"
)
