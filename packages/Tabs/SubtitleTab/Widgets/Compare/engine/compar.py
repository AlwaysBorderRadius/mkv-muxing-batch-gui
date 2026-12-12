"""Motor de comparacion estilo SubtitleEdit: alineado por contenido + diff por palabras."""
import difflib
import re

try:
    from .subs import normalize_text
except ImportError:
    from subs import normalize_text

KIND_LABEL = {
    "equal": "Igual",
    "numbering": "Solo nº",
    "resync": "Resync",
    "modified": "Modificado",
    "added": "Añadido",
    "removed": "Eliminado",
}


class Options:
    def __init__(self, ignore_formatting=True, ignore_whitespace=False,
                 ignore_numbering=True, tolerance_ms=500):
        self.ignore_formatting = ignore_formatting
        self.ignore_whitespace = ignore_whitespace
        self.ignore_numbering = ignore_numbering
        self.tolerance_ms = int(tolerance_ms)


class Pair:
    __slots__ = ("a_idx", "b_idx", "a", "b", "kind",
                 "d_start", "d_end", "time_diff", "word_ops")

    def __init__(self, a_idx, b_idx, a, b, kind="equal"):
        self.a_idx = a_idx
        self.b_idx = b_idx
        self.a = a
        self.b = b
        self.kind = kind
        self.d_start = 0
        self.d_end = 0
        self.time_diff = False
        self.word_ops = None  # opcodes de palabras para resaltar


def norm(cue, opt):
    return normalize_text(cue.raw, opt.ignore_formatting, opt.ignore_whitespace)


def _time_diff(a, b, tol):
    ds = b.start - a.start
    de = b.end - a.end
    return abs(ds) > tol or abs(de) > tol, ds, de


def word_diff_ops(a_text, b_text):
    """Opcodes a nivel de palabras (conservando espacios para pintar)."""
    ta = re.split(r"(\s+)", a_text)
    tb = re.split(r"(\s+)", b_text)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    return sm.get_opcodes()


def align(a_cues, b_cues, opt):
    an = [norm(c, opt) for c in a_cues]
    bn = [norm(c, opt) for c in b_cues]
    sm = difflib.SequenceMatcher(None, an, bn, autojunk=False)
    pairs = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                a = a_cues[i1 + k]
                b = b_cues[j1 + k]
                td, ds, de = _time_diff(a, b, opt.tolerance_ms)
                p = Pair(i1 + k, j1 + k, a, b, "equal")
                p.d_start, p.d_end, p.time_diff = ds, de, td
                if td:
                    p.kind = "resync"
                elif (i1 + k) != (j1 + k) and not opt.ignore_numbering:
                    p.kind = "numbering"
                pairs.append(p)
        elif tag == "delete":
            for k in range(i1, i2):
                pairs.append(Pair(k, None, a_cues[k], None, "removed"))
        elif tag == "insert":
            for k in range(j1, j2):
                pairs.append(Pair(None, k, None, b_cues[k], "added"))
        else:  # replace: emparejar en orden, como hace SE cuando el contenido cambio
            n = max(i2 - i1, j2 - j1)
            for k in range(n):
                ai = i1 + k if (i1 + k) < i2 else None
                bj = j1 + k if (j1 + k) < j2 else None
                if ai is not None and bj is not None:
                    a = a_cues[ai]
                    b = b_cues[bj]
                    td, ds, de = _time_diff(a, b, opt.tolerance_ms)
                    p = Pair(ai, bj, a, b, "modified")
                    p.d_start, p.d_end, p.time_diff = ds, de, td
                    # diff de palabras sobre texto plano (sin tags) para resaltar
                    p.word_ops = word_diff_ops(a.plain, b.plain)
                    pairs.append(p)
                elif ai is not None:
                    pairs.append(Pair(ai, None, a_cues[ai], None, "removed"))
                else:
                    pairs.append(Pair(None, bj, None, b_cues[bj], "added"))
    return pairs


def stats(pairs):
    s = {"equal": 0, "numbering": 0, "resync": 0, "modified": 0, "added": 0, "removed": 0}
    for p in pairs:
        s[p.kind] = s.get(p.kind, 0) + 1
    s["diff"] = s["modified"] + s["added"] + s["removed"] + s["resync"]
    s["total"] = len(pairs)
    return s


def summary_line(s):
    return (f'{s["modified"]} modificados, {s["added"]} añadidos, '
            f'{s["removed"]} eliminados, {s["resync"]} resync')


def delta_str(ms):
    sign = "+" if ms >= 0 else "−"
    return f"{sign}{abs(ms)}ms"
