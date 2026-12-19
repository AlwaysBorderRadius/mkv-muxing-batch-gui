"""Per-cue validators for cr-subfix corrections (conservative, stdlib only)."""

from __future__ import annotations

import re

REASON_CODES = (
    "inventada",
    "meme",
    "localismo",
    "calco_en",
    "inversa",
    "resumen_exceso",
    "honorifico_trato",
    "genero_numero",
    "persona_swap",
    "numero_unidad",
    "alcance_plural",
    "posesivo",
    "localizacion_censura",
    "intacta",
)

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_LINE_BREAK_RE = re.compile(r"\\[Nn]")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_WORD_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9']+")
_CREDIT_ROLE_RE = re.compile(
    r"^\s*(?:"
    r"TRADUCCI[ÓO]N(?:\s+Y\s+AJUSTE)?|ADAPTACI[ÓO]N|AJUSTE|EDICI[ÓO]N|"
    r"CONTROL\s+DE\s+CALIDAD|CORRECCI[ÓO]N|REVISI[ÓO]N|TIMING|KARAOKE|"
    r"ROMAJI|DIRECCI[ÓO]N|GUION|GUI[ÓO]N|M[ÚU]SICA|OPENING|ENDING|"
    r"TRANSLATION|EDITING|QC|TYPESETTING"
    r")\s*[:：]",
    re.IGNORECASE,
)

_NAME_STOPWORDS = frozenset(
    {
        "the",
        "this",
        "that",
        "these",
        "those",
        "there",
        "their",
        "they",
        "them",
        "then",
        "than",
        "what",
        "when",
        "where",
        "which",
        "while",
        "with",
        "from",
        "have",
        "will",
        "would",
        "could",
        "should",
        "just",
        "like",
        "know",
        "think",
        "want",
        "need",
        "pero",
        "como",
        "cuando",
        "donde",
        "aunque",
        "porque",
        "para",
        "entre",
        "desde",
        "hasta",
        "sobre",
        "todo",
        "toda",
        "todos",
        "todas",
        "este",
        "esta",
        "esto",
        "estos",
        "estas",
        "ese",
        "esa",
        "eso",
        "esos",
        "esas",
        "aquel",
        "aquella",
        "algo",
        "alguien",
        "nadie",
        "nada",
        "siempre",
        "nunca",
        "también",
        "tampoco",
        "entonces",
        "ahora",
        "aquí",
        "allí",
        "muy",
        "más",
        "menos",
        "bien",
        "mal",
        "solo",
        "sólo",
        "aún",
        "ya",
        "no",
        "sí",
        "si",
        "el",
        "la",
        "los",
        "las",
        "un",
        "una",
        "unos",
        "unas",
        "de",
        "del",
        "al",
        "en",
        "con",
        "sin",
        "por",
        "que",
        "qué",
        "quien",
        "quién",
        "cual",
        "cuál",
        "se",
        "su",
        "sus",
        "mi",
        "mis",
        "tu",
        "tus",
        "lo",
        "le",
        "les",
        "me",
        "te",
        "nos",
        "os",
        "yo",
        "tú",
        "él",
        "ella",
        "ellos",
        "ellas",
        "nosotros",
        "vosotros",
        "usted",
        "ustedes",
        "eres",
        "está",
        "están",
        "estoy",
        "somos",
        "son",
        "fue",
        "era",
        "ser",
        "estar",
        "hay",
        "tiene",
        "tengo",
        "hace",
        "hago",
        "dice",
        "digo",
    }
)

# Latin-America markers that must not be introduced by a correction.
LATINO_TERMS = (
    "ustedes",
    "carro",
    "carros",
    "computadora",
    "computadoras",
    "celular",
    "celulares",
    "platicar",
    "platica",
    "ahorita",
    "orale",
    "chido",
    "chida",
    "chevere",
    "troca",
    "chamba",
    "chamaco",
    "chamaca",
    "chamacos",
    "chamacas",
    "plomero",
    "plomeros",
    "rentar",
)

# English / romaji words that should only stay when a witness keeps them.
FOREIGN_HINTS = frozenset(
    {
        "the",
        "you",
        "your",
        "yours",
        "and",
        "what",
        "why",
        "how",
        "who",
        "this",
        "that",
        "these",
        "those",
        "with",
        "from",
        "have",
        "will",
        "would",
        "could",
        "should",
        "about",
        "there",
        "their",
        "they",
        "them",
        "then",
        "than",
        "when",
        "where",
        "which",
        "while",
        "just",
        "like",
        "know",
        "think",
        "want",
        "need",
        "gonna",
        "wanna",
        "aint",
        "dont",
        "cant",
        "wont",
        "senpai",
        "sempai",
        "sensei",
        "kouhai",
        "kohai",
        "tsuguko",
        "nakama",
        "onii",
        "onee",
        "chan",
        "kun",
        "sama",
        "desu",
        "baka",
        "kawaii",
        "sugoi",
        "arigatou",
        "itadakimasu",
    }
)


def ass_tags(text: str) -> tuple[str, ...]:
    return tuple(_ASS_TAG_RE.findall(text or ""))


def raw_to_plain(raw: str) -> str:
    text = _ASS_TAG_RE.sub("", raw or "")
    text = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    return text.replace("\u00a0", " ")


def normalize_new_raw(new_raw: str) -> str:
    text = str(new_raw or "").strip()
    text = re.sub(r"\r\n|\r|\n", r"\\N", text)
    return text


def line_count(raw: str) -> int:
    return len(_LINE_BREAK_RE.split(raw or ""))


def _has_word(word: str, text: str, case_sensitive: bool = False) -> bool:
    if not word:
        return False
    pattern = r"(?<![A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9])" + re.escape(word) + (
        r"(?![A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9])"
    )
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.search(pattern, text, flags) is not None


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text or "")]


def _numbers(text: str) -> list[str]:
    return _NUMBER_RE.findall(text or "")


def _name_tokens(text: str) -> list[str]:
    names = []
    for token in _WORD_RE.findall(text or ""):
        if len(token) < 2:
            continue
        if not any(ch.isupper() for ch in token):
            continue
        if len(token) == 2 and not any(ch.isdigit() for ch in token):
            continue
        if token.lower() in _NAME_STOPWORDS:
            continue
        names.append(token)
    return names


def _cps(plain: str, duration_ms: int) -> float:
    if duration_ms <= 0:
        return 0.0
    visible = re.sub(r"\s+", "", plain or "")
    return len(visible) / (duration_ms / 1000.0)


def validate_change(
    orig_raw: str,
    new_raw: str,
    en_text: str,
    lat_text: str,
    duration_ms: int,
) -> list[str]:
    """Return a list of violation codes (empty when the change is accepted)."""
    violations: list[str] = []
    new_text = normalize_new_raw(new_raw)
    orig_raw = str(orig_raw or "")
    if not new_text:
        return ["empty"]
    orig_plain = raw_to_plain(orig_raw)
    new_plain = raw_to_plain(new_text)

    if not new_plain.strip():
        return ["empty"]

    # Credits/credits lines are ignored: never change, abbreviate or reformat them.
    if _CREDIT_ROLE_RE.match(orig_plain) and (
        " ".join(new_plain.split()) != " ".join(orig_plain.split())
    ):
        violations.append("credit_line")

    # Line count: never more than 3 lines unless the original already had more.
    new_lines = line_count(new_text)
    orig_lines = line_count(orig_raw)
    max_lines = max(3, orig_lines)
    if new_lines > max_lines:
        violations.append(f"too_many_lines:{new_lines}>{max_lines}")
    if any(not part.strip() for part in _LINE_BREAK_RE.split(new_text)):
        violations.append("empty_line")

    # ASS tags and braces.
    if new_text.count("{") != new_text.count("}"):
        violations.append("unbalanced_braces")
    if ass_tags(new_text) != ass_tags(orig_raw):
        violations.append("ass_tags_changed")

    # Spanish opening/closing punctuation pairs.
    for opening, closing in (("¿", "?"), ("¡", "!")):
        if new_plain.count(opening) != new_plain.count(closing):
            violations.append(f"punctuation:{opening}{closing}")

    # Truncation / runaway expansion.
    orig_len = len(orig_plain.strip())
    new_len = len(new_plain.strip())
    if orig_len >= 20 and new_len < orig_len * 0.2:
        violations.append("truncated")
    if new_len > max(orig_len * 2.2 + 20, 120):
        violations.append("too_long")

    orig_words = set(_words(orig_plain))
    new_words = set(_words(new_plain))
    en_lower = str(en_text or "")
    lat_lower = str(lat_text or "")
    witness = f"{en_lower}\n{lat_lower}"
    en_numbers = set(_numbers(en_lower))
    lat_numbers = set(_numbers(lat_lower))

    # Latin-American terms introduced by the correction.
    for term in LATINO_TERMS:
        if term in new_words and term not in orig_words:
            violations.append(f"latino_term:{term}")

    # Shared names/terms kept by both witnesses must survive intact.
    for token in sorted(set(_name_tokens(orig_plain))):
        if (
            _has_word(token, en_lower, case_sensitive=True)
            and _has_word(token, lat_lower, case_sensitive=True)
            and not _has_word(token, new_plain, case_sensitive=True)
        ):
            violations.append(f"shared_name:{token}")

    # Numbers: additions need witness support (LATAM wins when witnesses
    # disagree); removals backed by any witness are rejected.
    orig_numbers = _numbers(orig_plain)
    new_numbers = _numbers(new_plain)
    for number in sorted(set(new_numbers) - set(orig_numbers)):
        in_lat = number in lat_numbers
        in_en = number in en_numbers
        if not in_lat and (not in_en or lat_numbers):
            violations.append(f"number_added:{number}")
    for number in sorted(set(orig_numbers) - set(new_numbers)):
        if number in lat_numbers or (number in en_numbers and not lat_numbers):
            violations.append(f"number_removed:{number}")

    # Foreign/romaji hints kept or introduced without witness support.
    orig_hints = {w for w in _words(orig_plain) if w in FOREIGN_HINTS}
    new_hints = {w for w in _words(new_plain) if w in FOREIGN_HINTS}
    for hint in sorted(new_hints):
        if (
            not _has_word(hint, witness)
            and hint in new_words
            and (hint in orig_hints or hint not in orig_words)
        ):
            violations.append(f"foreign_token:{hint}")

    # Reading speed (CPS) must not get worse beyond the allowed threshold.
    orig_cps = _cps(orig_plain, duration_ms)
    new_cps = _cps(new_plain, duration_ms)
    limit = max(25.0, orig_cps) + 1.0
    if new_cps > limit and new_cps > orig_cps + 1.0:
        violations.append(f"high_cps:{new_cps:.1f}")

    return violations
