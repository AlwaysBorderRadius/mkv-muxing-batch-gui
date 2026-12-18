"""Comparison engine, SubtitleEdit style: time-anchored align + word diff."""

import difflib
import re
from collections import Counter
from statistics import median

try:
    from .subs import normalize_text
except ImportError:
    from subs import normalize_text

try:
    from packages.Startup.I18n import tr
except ImportError:  # pragma: no cover - direct engine path fallback

    def tr(text: str, **params: object) -> str:
        return text.format(**params) if params else text


KIND_LABEL = {
    "equal": "Igual",
    "numbering": "Solo nº",
    "resync": "Resync",
    "modified": "Modificado",
    "added": "Añadido",
    "removed": "Eliminado",
}

# Anchor search bounds (mid-file insertions/deletions).
LOOKAHEAD_LINES = 100
LOOKAHEAD_MS = 180000
MIN_ANCHOR_LEN = 10
MIN_TIME_ANCHORED_RATIO = 0.2
MIN_OFFSET_ANCHORS = 5


class Options:
    def __init__(
        self,
        ignore_formatting=True,
        ignore_whitespace=False,
        ignore_numbering=True,
        tolerance_ms=500,
        show_codes=False,
        pair_identical_slots=False,
    ):
        self.ignore_formatting = ignore_formatting
        self.ignore_whitespace = ignore_whitespace
        self.ignore_numbering = ignore_numbering
        self.tolerance_ms = int(tolerance_ms)
        # Display only: diff/highlight raw ASS codes instead of plain text.
        # Alignment always uses norm(); classification always uses norm().
        self.show_codes = bool(show_codes)
        # Pair leftover cues with identical (start, end) even when out of
        # order (equal if text matches, modified if it changed).
        self.pair_identical_slots = bool(pair_identical_slots)


class Pair:
    __slots__ = (
        "a_idx",
        "b_idx",
        "a",
        "b",
        "kind",
        "d_start",
        "d_end",
        "time_diff",
        "a_num",
        "b_num",
        "a_moved",
        "b_moved",
    )

    def __init__(self, a_idx, b_idx, a, b, kind="equal"):
        self.a_idx = a_idx
        self.b_idx = b_idx
        self.a = a
        self.b = b
        self.kind = kind
        self.d_start = 0
        self.d_end = 0
        self.time_diff = False
        # Display: original file numbers (1-based) and whether sorting
        # by time moved the cue. Set by align(); -1/False fallback.
        self.a_num = None
        self.b_num = None
        self.a_moved = False
        self.b_moved = False


def norm(cue, opt):
    return normalize_text(cue.raw, opt.ignore_formatting, opt.ignore_whitespace)


def pair_key(cue, opt):
    """Case-folded pairing key: caps/tag-only variants still match.

    Ellipsis variants ("..." vs U+2026) fold for pairing only, so
    ripper-typographic pairs still meet (other spellings like ".."
    do not fold); classification (equal vs
    modified) keeps the case-sensitive norm, so the dots still show
    up as a change instead of vanishing.
    """
    return norm(cue, opt).replace("…", "...").casefold()


def _time_diff(a, b, tol):
    ds = b.start - a.start
    de = b.end - a.end
    return abs(ds) > tol or abs(de) > tol, ds, de


def _char_runs(a_chunk, b_chunk):
    """Char-level diff of two non-blank chunks; returns (a,b) runs."""
    sm = difflib.SequenceMatcher(None, a_chunk, b_chunk, autojunk=False)
    a_runs, b_runs = [], []
    for tag, x1, x2, y1, y2 in sm.get_opcodes():
        if tag == "equal":
            a_runs.append([a_chunk[x1:x2], False])
            b_runs.append([b_chunk[y1:y2], False])
        elif tag == "delete":
            a_runs.append([a_chunk[x1:x2], True])
        elif tag == "insert":
            b_runs.append([b_chunk[y1:y2], True])
        else:
            a_runs.append([a_chunk[x1:x2], True])
            b_runs.append([b_chunk[y1:y2], True])
    return a_runs, b_runs


def diff_token_sides(a_text, b_text):
    """Word split with char-level refinement; returns (a,b) token lists."""
    ta = re.split(r"(\s+)", a_text)
    tb = re.split(r"(\s+)", b_text)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    a_out, b_out = [], []
    for tag, a1, a2, b1, b2 in sm.get_opcodes():
        ca = "".join(ta[a1:a2])
        cb = "".join(tb[b1:b2])
        if tag == "equal":
            if ca:
                a_out.append([ca, False])
            if cb:
                b_out.append([cb, False])
        elif tag == "delete":
            if ca:
                a_out.append([ca, True])
        elif tag == "insert":
            if cb:
                b_out.append([cb, True])
        elif ca.strip() and cb.strip():
            ra, rb = _char_runs(ca, cb)
            a_out.extend(ra)
            b_out.extend(rb)
        else:
            if ca:
                a_out.append([ca, True])
            if cb:
                b_out.append([cb, True])
    if not a_out:
        a_out.append(["", True])
    if not b_out:
        b_out.append(["", True])
    return a_out, b_out


def _overlaps(a0, a1, b0, b1):
    if a0 == a1:
        return b0 <= a0 <= b1
    if b0 == b1:
        return a0 <= b0 <= a1
    return a0 < b1 and b0 < a1


def _classify_pair(a_idx, b_idx, a, b, ta, tb, opt):
    """Build an equal/modified pair; time flag from raw cue times."""
    td, ds, de = _time_diff(a, b, opt.tolerance_ms)
    kind = "equal"
    if ta != tb:
        kind = "modified"
    elif td:
        kind = "resync"
    # NOTE: no "numbering" kind in time-anchored mode. Once a block is
    # inserted/removed upstream, every later index differs, so the index
    # carries no signal. Both numbers are still shown in the header.
    p = Pair(a_idx, b_idx, a, b, kind)
    p.d_start, p.d_end, p.time_diff = ds, de, td
    return p


def estimate_global_offset(a_cues, b_cues, opt):
    """Median start delta over texts unique on both sides (ms).

    Returns 0 when there is no consensus (too few anchors or the
    median fits inside the tolerance already).
    """
    an = [norm(c, opt) for c in a_cues]
    bn = [norm(c, opt) for c in b_cues]
    kn = [t.replace("…", "...").casefold() for t in an]
    kn_b = [t.replace("…", "...").casefold() for t in bn]
    ca, cb = Counter(kn), Counter(kn_b)
    first_a = {}
    for idx, (text, raw) in enumerate(zip(kn, an)):
        if raw.strip() and len(raw.strip()) >= MIN_ANCHOR_LEN:
            first_a.setdefault(text, idx)
    first_b = {}
    for idx, (text, raw) in enumerate(zip(kn_b, bn)):
        if raw.strip() and len(raw.strip()) >= MIN_ANCHOR_LEN:
            first_b.setdefault(text, idx)
    deltas = []
    for text, i in first_a.items():
        if ca[text] == 1 and cb.get(text, 0) == 1:
            deltas.append(a_cues[i].start - b_cues[first_b[text]].start)
    if len(deltas) < MIN_OFFSET_ANCHORS:
        return 0
    med = int(median(deltas))
    if abs(med) <= opt.tolerance_ms:
        return 0
    return med


def _build_text_index(keys, norms):
    """Index pairing keys; eligibility measured on the raw norm text."""
    index = {}
    for pos, (text, raw) in enumerate(zip(keys, norms)):
        if raw.strip() and len(raw.strip()) >= MIN_ANCHOR_LEN:
            index.setdefault(text, []).append(pos)
    return index


# Pair exact long texts directly even without overlap, but only for
# modest deltas: whole-episode moves beyond this go through the global
# offset estimate instead. Confirmation avoids hijacks by repeated lines
# (e.g. a chorus missing in one file pairing with its later occurrence).
REBASE_MAX_DELTA_MS = 30000

# Near slots to scan for an exact (start, end) counterpart when damage
# containment would otherwise mis-pair overlapping lines (karaoke/sign
# clusters, credit blocks at end of file with no exact anchor ahead).
# Calibrated on that case: counterparts sit within a few positions, so a
# small window avoids turning big divergences into gap rivers.
SLOT_LOOKAHEAD = 4

# Damage containment still pairs anything overlapping as modified; above
# this shifted delta it leaves honest gaps instead. Capped independently
# of the resync tolerance: tol=10000 ("less noise") must not resurrect
# phantoms, while tol=0 keeps its strict meaning via min().
GAP_MAX_DELTA_MS = 2000


def _find_slot(cue, cues, start, near=SLOT_LOOKAHEAD):
    """First index past `start` with the exact same (start, end) slot."""
    # A (0, 0) slot means failed time parsing, not a real cue: never
    # claim it, or broken cues would pair with each other by accident.
    if cue.start == 0 and cue.end == 0:
        return None
    for k in range(start + 1, min(len(cues), start + 1 + near)):
        if cues[k].start == 0 and cues[k].end == 0:
            continue
        if cues[k].start == cue.start and cues[k].end == cue.end:
            return k
    return None


def _anchor_confirmed(an, bn, ao, bo, ai, bj):
    """Second exact match right after (or file end): not a coincidence.

    Length eligibility is measured on the case-sensitive norm so
    casefold expansions cannot shift the threshold; file tail
    auto-confirms (nothing left to contradict it).
    """
    if ai + 1 >= len(an) or bj + 1 >= len(bn):
        return True
    return (
        an[ai + 1] == bn[bj + 1]
        and len(ao[ai + 1].strip()) >= MIN_ANCHOR_LEN
        and len(bo[bj + 1].strip()) >= MIN_ANCHOR_LEN
    )


def _exact_pair_ok(an, bn, ao, bo, ai, bj):
    if ai >= len(an) or bj >= len(bn):
        return False
    if an[ai] != bn[bj] or len(ao[ai].strip()) < MIN_ANCHOR_LEN:
        return False
    return _anchor_confirmed(an, bn, ao, bo, ai, bj)


def _find_anchor(an, bn, a_cues, b_cues, ao, bo, a_index, b_index, i, j, shift, opt):
    """Find an exact-text re-anchor point ahead. Return (ai, bj) or None.

    Prefers anchors confirmed by a second consecutive exact match, so a
    repeated everyday phrase cannot hijack the alignment on its own.
    """
    n, m = len(an), len(bn)
    a0 = a_cues[i].start if i < n else None
    b0 = (b_cues[j].start + shift) if j < m else None
    best = None  # (unconfirmed, far, skipped_total, -text_len, ai, bj)
    for k in range(min(LOOKAHEAD_LINES, n - i)):
        ai = i + k
        if a0 is not None and a_cues[ai].start - a0 > LOOKAHEAD_MS:
            break
        for bj in b_index.get(an[ai], ())[:12]:
            if bj < j:
                continue
            if b0 is not None and (b_cues[bj].start + shift) - b0 > LOOKAHEAD_MS:
                continue
            raw_delta = abs(a_cues[ai].start - (b_cues[bj].start + shift))
            unconfirmed = 0 if _anchor_confirmed(an, bn, ao, bo, ai, bj) else 1
            far = 0 if raw_delta <= opt.tolerance_ms else 1
            cand = (unconfirmed, far, k + (bj - j), -len(an[ai]), ai, bj)
            if best is None or cand < best:
                best = cand
    for k in range(min(LOOKAHEAD_LINES, m - j)):
        bj = j + k
        if b0 is not None and (b_cues[bj].start + shift) - b0 > LOOKAHEAD_MS:
            break
        for ai in a_index.get(bn[bj], ())[:12]:
            if ai < i:
                continue
            if a0 is not None and a_cues[ai].start - a0 > LOOKAHEAD_MS:
                continue
            raw_delta = abs(a_cues[ai].start - (b_cues[bj].start + shift))
            unconfirmed = 0 if _anchor_confirmed(an, bn, ao, bo, ai, bj) else 1
            far = 0 if raw_delta <= opt.tolerance_ms else 1
            cand = (unconfirmed, far, (ai - i) + k, -len(bn[bj]), ai, bj)
            if best is None or cand < best:
                best = cand
    if best is None:
        return None
    return best[4], best[5]


def _align_anchored(a_cues, b_cues, opt, shift):
    """Time-anchored walk with text gate and lookahead re-anchor."""
    an = [pair_key(c, opt) for c in a_cues]
    bn = [pair_key(c, opt) for c in b_cues]
    ao = [norm(c, opt) for c in a_cues]
    bo = [norm(c, opt) for c in b_cues]
    a_index = _build_text_index(an, ao)
    b_index = _build_text_index(bn, bo)
    return _walk(an, bn, ao, bo, a_cues, b_cues, a_index, b_index, opt, shift)


def _walk(an, bn, ao, bo, a_cues, b_cues, a_index, b_index, opt, shift):
    n, m = len(an), len(bn)
    pairs = []
    i = j = 0
    while i < n and j < m:
        a, b = a_cues[i], b_cues[j]
        if (
            _exact_pair_ok(an, bn, ao, bo, i, j)
            and abs((a.start - b.start) - shift) <= (REBASE_MAX_DELTA_MS)
            and abs((a.end - b.end) - shift) <= REBASE_MAX_DELTA_MS
        ):
            # Same long line found on both sides even if shifted (moved
            # episode head): rebase the local shift and pair it. The
            # shift-aware gate keeps this consistent after a global
            # offset or a previous re-anchor.
            shift = a.start - b.start
            pairs.append(_classify_pair(i, j, a, b, ao[i], bo[j], opt))
            i += 1
            j += 1
            continue
        bs, be = b.start + shift, b.end + shift
        if not _overlaps(a.start, a.end, bs, be):
            # Identical text without time overlap: same line shifted by a
            # bounded delta. Pair as resync/modified instead of dropping one
            # side, which would desync every following cue.
            if (
                an[i] == bn[j]
                and (
                    (
                        i + 1 < n
                        and j + 1 < m
                        and an[i + 1] == bn[j + 1]
                        and len(ao[i + 1].strip()) >= MIN_ANCHOR_LEN
                        and len(bo[j + 1].strip()) >= MIN_ANCHOR_LEN
                    )
                    or (i + 1 >= n and j + 1 >= m)
                )
                and abs((a.start - b.start) - shift) <= REBASE_MAX_DELTA_MS
                and abs((a.end - b.end) - shift) <= REBASE_MAX_DELTA_MS
            ):
                shift = a.start - b.start
                pairs.append(_classify_pair(i, j, a, b, ao[i], bo[j], opt))
                i += 1
                j += 1
                continue
            if a.end <= bs:
                pairs.append(Pair(i, None, a, None, "removed"))
                i += 1
            else:
                pairs.append(Pair(None, j, None, b, "added"))
                j += 1
            continue
        if an[i] == bn[j]:
            # Same text overlapping in time: same line (rebase local
            # shift on real moves so later behind/overlap tests stay
            # in the right frame; raw times are still reported).
            shift = a.start - b.start
            pairs.append(_classify_pair(i, j, a, b, ao[i], bo[j], opt))
            i += 1
            j += 1
            continue
        hit = _find_anchor(
            an, bn, a_cues, b_cues, ao, bo, a_index, b_index, i, j, shift, opt
        )
        if hit is None:
            # Same exact slot just ahead on either side (karaoke/sign
            # clusters, credit blocks): leave the current cue as a gap so
            # the identical-slot post-pass can claim the pair, instead of
            # mis-pairing overlapping lines as modified with huge deltas.
            if _find_slot(a_cues[i], b_cues, j) is not None:
                pairs.append(Pair(i, None, a_cues[i], None, "removed"))
                i += 1
                continue
            if _find_slot(b_cues[j], a_cues, i) is not None:
                pairs.append(Pair(None, j, None, b_cues[j], "added"))
                j += 1
                continue
            # Same shifted moment but different wording: a genuine
            # rewrite. Anything further apart with no anchor is
            # unrelated: leave honest gaps instead of a modified pair
            # with a huge delta. Same shape as _time_diff, but measured
            # in the walk's shifted frame so rebased regions still pair.
            # A stale shift degrades to gaps (never to a bogus pair);
            # same-text lines never reach here (exact branch above).
            ds = a.start - (b.start + shift)
            de = a.end - (b.end + shift)
            gap_tol = min(opt.tolerance_ms, GAP_MAX_DELTA_MS)
            if abs(ds) > gap_tol or abs(de) > gap_tol:
                # Advance the earlier-ending side (ties go to removed,
                # mirroring the non-overlap branch below).
                if a.end <= be:
                    pairs.append(Pair(i, None, a_cues[i], None, "removed"))
                    i += 1
                else:
                    pairs.append(Pair(None, j, None, b_cues[j], "added"))
                    j += 1
                continue
            # Damage containment: pair current as modified, move on.
            pairs.append(_classify_pair(i, j, a, b, ao[i], bo[j], opt))
            i += 1
            j += 1
        else:
            ai, bj = hit
            for x in range(i, ai):
                pairs.append(Pair(x, None, a_cues[x], None, "removed"))
            for y in range(j, bj):
                pairs.append(Pair(None, y, None, b_cues[y], "added"))
            # Rebase the local shift on the anchor (raw times still
            # reported, so moved lines keep their real delta).
            shift = a_cues[ai].start - b_cues[bj].start
            i, j = ai, bj
    while i < n:
        pairs.append(Pair(i, None, a_cues[i], None, "removed"))
        i += 1
    while j < m:
        pairs.append(Pair(None, j, None, b_cues[j], "added"))
        j += 1
    return pairs


def _anchored_ratio(pairs, a_cues, b_cues):
    both = sum(1 for p in pairs if p.a is not None and p.b is not None)
    return both / max(len(a_cues), len(b_cues), 1)


def _align_content(a_cues, b_cues, opt, a_orig=None, b_orig=None):
    """Legacy content matcher (last resort). Keeps numbering behavior.

    Matches on case-folded keys like the anchored walk, but classifies
    with the case-sensitive norm so caps-only changes still show.
    `a_orig`/`b_orig` map working positions to original file numbers;
    the "numbering" kind compares those, so it stays meaningful when
    the input was reordered by time.
    """
    an = [pair_key(c, opt) for c in a_cues]
    bn = [pair_key(c, opt) for c in b_cues]
    ao = [norm(c, opt) for c in a_cues]
    bo = [norm(c, opt) for c in b_cues]
    sm = difflib.SequenceMatcher(None, an, bn, autojunk=False)
    pairs = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                a = a_cues[i1 + k]
                b = b_cues[j1 + k]
                td, ds, de = _time_diff(a, b, opt.tolerance_ms)
                if ao[i1 + k] != bo[j1 + k]:
                    p = Pair(i1 + k, j1 + k, a, b, "modified")
                else:
                    p = Pair(i1 + k, j1 + k, a, b, "equal")
                p.d_start, p.d_end, p.time_diff = ds, de, td
                if p.kind == "equal":
                    if td:
                        p.kind = "resync"
                    elif not opt.ignore_numbering and _renumbered(
                        a_orig, b_orig, i1 + k, j1 + k
                    ):
                        p.kind = "numbering"
                pairs.append(p)
        elif tag == "delete":
            for k in range(i1, i2):
                pairs.append(Pair(k, None, a_cues[k], None, "removed"))
        elif tag == "insert":
            for k in range(j1, j2):
                pairs.append(Pair(None, k, None, b_cues[k], "added"))
        else:  # replace: pair in order
            total = max(i2 - i1, j2 - j1)
            for k in range(total):
                ai = i1 + k if (i1 + k) < i2 else None
                bj = j1 + k if (j1 + k) < j2 else None
                if ai is not None and bj is not None:
                    a = a_cues[ai]
                    b = b_cues[bj]
                    td, ds, de = _time_diff(a, b, opt.tolerance_ms)
                    p = Pair(ai, bj, a, b, "modified")
                    p.d_start, p.d_end, p.time_diff = ds, de, td
                    pairs.append(p)
                elif ai is not None:
                    pairs.append(Pair(ai, None, a_cues[ai], None, "removed"))
                else:
                    pairs.append(Pair(None, bj, None, b_cues[bj], "added"))
    return pairs


def _renumbered(a_orig, b_orig, ai, bj):
    """True when the two cues held different file numbers."""
    if a_orig is None or b_orig is None:
        return ai != bj
    return a_orig[ai] != b_orig[bj]


def align(a_cues, b_cues, opt):
    # Optional disorder tolerance: stable sort by time, since the anchored
    # walk assumes monotonic times. Off only skips the time sort and the
    # identical-slot rescue; shifted identical-text rescue is always on.
    # Original file numbers are kept for display; moved cues are flagged.
    tolerate = bool(getattr(opt, "pair_identical_slots", False))
    if tolerate:
        a_ord, a_orig, a_moved = _order_cues(a_cues)
        b_ord, b_orig, b_moved = _order_cues(b_cues)
    else:
        a_ord, b_ord = list(a_cues), list(b_cues)
        a_orig = list(range(len(a_cues)))
        b_orig = list(range(len(b_cues)))
        a_moved = [False] * len(a_cues)
        b_moved = [False] * len(b_cues)
    if not a_ord or not b_ord:
        pairs = []
        for k, cue in enumerate(a_ord):
            pairs.append(Pair(k, None, cue, None, "removed"))
        for k, cue in enumerate(b_ord):
            pairs.append(Pair(None, k, None, cue, "added"))
        _annotate(pairs, a_orig, a_moved, b_orig, b_moved)
        return pairs
    pairs = _align_anchored(a_ord, b_ord, opt, shift=0)
    if _rescued_ratio(pairs, a_ord, b_ord, opt) < MIN_TIME_ANCHORED_RATIO:
        offset = estimate_global_offset(a_ord, b_ord, opt)
        if offset:
            shifted = _align_anchored(a_ord, b_ord, opt, shift=offset)
            if _rescued_ratio(shifted, a_ord, b_ord, opt) >= MIN_TIME_ANCHORED_RATIO:
                pairs = shifted
        if _rescued_ratio(pairs, a_ord, b_ord, opt) < MIN_TIME_ANCHORED_RATIO:
            pairs = _align_content(a_ord, b_ord, opt, a_orig, b_orig)
    _annotate(pairs, a_orig, a_moved, b_orig, b_moved)
    if tolerate:
        pairs = _pair_identical_slots(pairs, opt)
    pairs = _pair_shifted_text(pairs, opt)
    return pairs


def _rescued_ratio(pairs, a_cues, b_cues, opt):
    """Anchored ratio counting what the rescue passes would claim.

    Pure probe (no mutation): identical-slot leftovers and shifted
    identical-text leftovers depress the walk ratio and could push
    borderline files into the legacy content fallback, which reintroduces
    the very mis-pairings the lookahead avoided. The gate measures the
    rescued ratio; the pairs themselves are rescued once, at the end, only
    when pair_identical_slots is on for slots (text rescue is always on).
    """
    rescued = pairs
    if getattr(opt, "pair_identical_slots", False):
        rescued = _pair_identical_slots(rescued, opt)
    rescued = _pair_shifted_text(rescued, opt)
    return _anchored_ratio(rescued, a_cues, b_cues)


def _order_cues(cues):
    """Stable (start, end) order. Returns (ordered, orig_idx, moved).

    Only cues involved in a file-order inversion are flagged as moved
    (a cue that merely shifts position without inverting neighbours
    is not flagged); ties keep file order and are never flagged.
    Moved is reported in original file coordinates, then mapped to
    sorted positions.
    """
    n = len(cues)
    starts = [c.start for c in cues]
    file_moved = [
        (k > 0 and starts[k] < starts[k - 1]) or (k + 1 < n and starts[k + 1] < starts[k])
        for k in range(n)
    ]
    order = sorted(range(n), key=lambda k: (cues[k].start, cues[k].end, k))
    return [cues[k] for k in order], order, [file_moved[k] for k in order]


def _annotate(pairs, a_orig, a_moved, b_orig, b_moved):
    """Fill display numbers (1-based file order) and moved flags."""
    for p in pairs:
        if p.a_idx is not None:
            p.a_num = a_orig[p.a_idx] + 1
            p.a_moved = bool(a_moved[p.a_idx])
        if p.b_idx is not None:
            p.b_num = b_orig[p.b_idx] + 1
            p.b_moved = bool(b_moved[p.b_idx])


def _pair_shifted_text(pairs, opt):
    """Pair leftover removed+added cues with identical text shifted in time.

    Recovers identical lines the time walk left as separate gaps (e.g. a
    short or extra cue desynced the cursor before a resynced block). Matches
    in order, requires context confirmation for short/single lines (run,
    neighbour pair or file tail), and uses a shift-aware delta; keeps the
    removed slot's position, like the identical-slot rescue.
    """
    removed = []
    added = []
    paired_by_a = {}
    pair_deltas = []
    max_a = max_b = -1
    for pos, p in enumerate(pairs):
        if p.a_idx is not None:
            max_a = max(max_a, p.a_idx)
        if p.b_idx is not None:
            max_b = max(max_b, p.b_idx)
        if p.a is not None and p.b is not None:
            paired_by_a[p.a_idx] = p
            pair_deltas.append((p.a.start - p.b.start, p.a.end - p.b.end))
        if p.kind == "removed" and p.a is not None:
            if p.a.start == 0 and p.a.end == 0:
                continue
            key = pair_key(p.a, opt)
            if key.strip():
                removed.append((pos, p, key, norm(p.a, opt)))
        elif p.kind == "added" and p.b is not None:
            if p.b.start == 0 and p.b.end == 0:
                continue
            key = pair_key(p.b, opt)
            if key.strip():
                added.append((pos, p, key, norm(p.b, opt)))
    if not removed or not added:
        return pairs
    median_delta = None
    if pair_deltas:
        median_delta = (
            int(median(d for d, _ in pair_deltas)),
            int(median(d for _, d in pair_deltas)),
        )

    def shift_ok(a, b, a_idx, b_idx):
        ds = a.start - b.start
        de = a.end - b.end
        if abs(ds) <= REBASE_MAX_DELTA_MS and abs(de) <= REBASE_MAX_DELTA_MS:
            return True
        refs = []
        for ai, bi in ((a_idx - 1, b_idx - 1), (a_idx + 1, b_idx + 1)):
            np = paired_by_a.get(ai)
            if np is not None and np.b_idx == bi:
                refs.append((np.a.start - np.b.start, np.a.end - np.b.end))
        if median_delta is not None:
            refs.append(median_delta)
        return any(
            abs(ds - rs) <= REBASE_MAX_DELTA_MS and abs(de - re) <= REBASE_MAX_DELTA_MS
            for rs, re in refs
        )

    def context_ok(a_idx, b_idx):
        if a_idx == max_a and b_idx == max_b:
            return True
        for ai, bi in ((a_idx - 1, b_idx - 1), (a_idx + 1, b_idx + 1)):
            np = paired_by_a.get(ai)
            if np is not None and np.b_idx == bi:
                return True
        return False

    sm = difflib.SequenceMatcher(
        None,
        [k for _, _, k, _ in removed],
        [k for _, _, k, _ in added],
        autojunk=False,
    )
    drop = set()
    out = list(pairs)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            continue
        cand = []
        for k in range(i2 - i1):
            rpos, rp, _rk, rnorm = removed[i1 + k]
            apos, ap, _ak, anorm = added[j1 + k]
            a, b = rp.a, ap.b
            if not shift_ok(a, b, rp.a_idx, ap.b_idx):
                continue
            cand.append((rpos, rp, apos, ap, a, b, rnorm, anorm))
        run_ok = len(cand) >= 2 and all(
            cand[k][1].a_idx == cand[k - 1][1].a_idx + 1
            and cand[k][3].b_idx == cand[k - 1][3].b_idx + 1
            for k in range(1, len(cand))
        )
        for rpos, rp, apos, ap, a, b, rnorm, anorm in cand:
            if not (
                run_ok
                or (
                    len(rnorm.strip()) >= MIN_ANCHOR_LEN
                    and len(anorm.strip()) >= MIN_ANCHOR_LEN
                )
                or context_ok(rp.a_idx, ap.b_idx)
            ):
                continue
            np = _classify_pair(rp.a_idx, ap.b_idx, a, b, rnorm, anorm, opt)
            np.a_num, np.a_moved = rp.a_num, rp.a_moved
            np.b_num, np.b_moved = ap.b_num, ap.b_moved
            out[rpos] = np
            drop.add(apos)
    if not drop:
        return pairs
    return [p for pos, p in enumerate(out) if pos not in drop]


def _pair_identical_slots(pairs, opt):
    """Pair leftover removed+added cues sharing the exact same slot.

    Opt-in (Options.pair_identical_slots): identical (start, end) on
    both sides is claimed as equal/modified regardless of position.
    Karaoke-only lines have no same-slot counterpart and stay gaps.
    The new pair keeps the removed slot's position, so the table may
    show a time jump between neighbouring rows when order was broken.
    When several leftovers share one slot, they pair positionally
    (first with first); counts stay right, attribution may not.
    """
    removed = {}
    added = {}
    for pos, p in enumerate(pairs):
        if p.kind == "removed" and p.a is not None:
            if p.a.start == 0 and p.a.end == 0:
                continue
            removed.setdefault((p.a.start, p.a.end), []).append(pos)
        elif p.kind == "added" and p.b is not None:
            if p.b.start == 0 and p.b.end == 0:
                continue
            added.setdefault((p.b.start, p.b.end), []).append(pos)
    drop = set()
    out = list(pairs)
    for key, rlist in removed.items():
        for rpos, apos in zip(rlist, added.get(key, [])):
            rp, ap = out[rpos], out[apos]
            ta, tb = norm(rp.a, opt), norm(ap.b, opt)
            np = _classify_pair(rp.a_idx, ap.b_idx, rp.a, ap.b, ta, tb, opt)
            np.a_num, np.a_moved = rp.a_num, rp.a_moved
            np.b_num, np.b_moved = ap.b_num, ap.b_moved
            out[rpos] = np
            drop.add(apos)
    return [p for pos, p in enumerate(out) if pos not in drop]


def stats(pairs):
    # NOTE: numbering never triggers replacement (ui_replace_all uses
    # diff): an index-only difference is not a real change, and in
    # time-anchored mode numbering is not even emitted (see _classify).
    s = {"equal": 0, "numbering": 0, "resync": 0, "modified": 0, "added": 0, "removed": 0}
    for p in pairs:
        s[p.kind] = s.get(p.kind, 0) + 1
    s["diff"] = s["modified"] + s["added"] + s["removed"] + s["resync"]
    s["total"] = len(pairs)
    return s


def summary_line(s):
    return tr(
        "{modified} modified, {added} added, {removed} removed, {resync} resync",
        modified=s["modified"],
        added=s["added"],
        removed=s["removed"],
        resync=s["resync"],
    )


def delta_str(ms):
    sign = "+" if ms >= 0 else "−"
    return f"{sign}{abs(ms)}ms"
