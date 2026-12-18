"""Lector disperso de subtitulos en .mkv (estilo SubtitleEdit, sin mkvextract).

En vez de leer el archivo entero como hace mkvextract, recorre la estructura
de clusters leyendo solo la cabecera de cada bloque y SALTA (seek) por encima
de los payloads de video/audio. Solo lee integros los bloques de la pista
pedida. En archivos de varios GB esto pasa de ~20 s en frio a pocos segundos.

Soporta: S_TEXT/ASS, S_TEXT/SSA (-> .ass) y S_TEXT/UTF8 (-> .srt),
bloques simples y BlockGroup (con BlockDuration), compresion zlib y
header-stripping. Cualquier otra cosa -> FastReadError y el llamante usa
mkvextract como fallback.
"""

import os
import zlib

try:
    from packages.Startup.I18n import tr
except ImportError:  # pragma: no cover - direct engine path fallback

    def tr(text: str, **params: object) -> str:
        return text.format(**params) if params else text


# IDs EBML que nos interesan (con bit marcador incluido, como los lee el parser)
_EBML = 0x1A45DFA3
_SEGMENT = 0x18538067
_INFO = 0x1549A966
_TIME_SCALE = 0x2AD7B1
_TRACKS = 0x1654AE6B
_TRACK_ENTRY = 0xAE
_TRACK_NUMBER = 0xD7
_TRACK_TYPE = 0x83
_TRACK_NAME = 0x536E
_TRACK_LANG = 0x22B59C
_TRACK_CODEC = 0x86
_TRACK_PRIVATE = 0x63A2
_TRACK_ENC = 0x6D80
Cluster = 0x1F43B675
_TIMECODE = 0xE7
_SIMPLE = 0xA3
_GROUP = 0xA0
_BLOCK = 0xA1
_DURATION = 0x9B


class FastReadError(Exception):
    """El lector rapido no puede con este archivo: usar mkvextract."""


def _vlen(first):
    mask, ln = 0x80, 1
    while ln <= 8:
        if first & mask:
            return ln
        mask >>= 1
        ln += 1
    return 0


class _R:
    """Lector EBML minimo sobre un fichero con seeks."""

    def __init__(self, f):
        self.f = f

    def _bytes(self, n):
        b = self.f.read(n)
        if len(b) != n:
            raise FastReadError(tr("truncated or unreadable file"))
        return b

    def vint(self, keep_marker):
        """Devuelve (valor, longitud). Tamanos: -1 = desconocido."""
        b0 = self.f.read(1)
        if not b0:
            return None, 0
        first = b0[0]
        ln = _vlen(first)
        if ln == 0:
            raise FastReadError(tr("invalid VINT"))
        val = first
        if ln > 1:
            for b in self._bytes(ln - 1):
                val = (val << 8) | b
        if keep_marker:
            return val, ln
        total = 7 * ln
        val &= (1 << total) - 1
        if val == (1 << total) - 1:
            return -1, ln
        return val, ln

    def eid(self):
        v, _ = self.vint(True)
        return v

    def size(self):
        v, _ = self.vint(False)
        return v

    def u(self, n):
        return int.from_bytes(self._bytes(n), "big")

    def s16(self):
        return int.from_bytes(self._bytes(2), "big", signed=True)

    def skip(self, n):
        self.f.seek(n, os.SEEK_CUR)

    def text(self, n, enc="utf-8"):
        raw = self._bytes(n)
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            return raw.decode(enc, errors="replace")


def _split_ass_header(header):
    """Divide la cabecera ASS en (cabecera_hasta_Format, resto_final).

    Las secciones tras [Events] ([Fonts], Extradata...) van DESPUES de los
    Dialogue, como hace mkvextract; si fueran antes, los parsers que paran
    en la siguiente seccion no verian los dialogos.
    """
    lines = header.splitlines(keepends=True)
    ev = None
    for i, l in enumerate(lines):
        if l.strip().lower() == "[events]":
            ev = i
            break
    if ev is None:
        raise FastReadError(tr("ASS header without [Events] section"))
    fmt = None
    for j in range(ev + 1, len(lines)):
        s = lines[j].strip()
        if not s or s.startswith(";"):
            continue
        if s.lower().startswith("format:"):
            fmt = j
        break
    if fmt is None:
        raise FastReadError(tr("ASS header without Format line in [Events]"))
    head = "".join(lines[: fmt + 1])
    if not head.endswith("\n"):
        head += "\n"
    tail = "".join(lines[fmt + 1 :])
    return head, tail


def _ass_ts(ms):
    if ms < 0:
        ms = 0
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    cs = (ms % 1000) // 10
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _srt_ts(ms):
    if ms < 0:
        ms = 0
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms % 1000:03d}"


def _read_header(r, seg_end):
    """Lee Info + Tracks. Devuelve (scale, {num: info})."""
    scale = 1000000
    tracks = {}
    f = r.f
    while f.tell() < seg_end:
        pos = f.tell()
        eid = r.eid()
        if eid is None:
            break
        sz = r.size()
        if eid == _INFO:
            end = f.tell() + sz
            while f.tell() < end:
                i2 = r.eid()
                s2 = r.size()
                if i2 == _TIME_SCALE:
                    scale = r.u(s2)
                else:
                    r.skip(s2)
        elif eid == _TRACKS:
            end = f.tell() + sz
            while f.tell() < end:
                i2 = r.eid()
                s2 = r.size()
                if i2 != _TRACK_ENTRY:
                    r.skip(s2)
                    continue
                eend = f.tell() + s2
                t = {
                    "number": 0,
                    "type": 0,
                    "lang": "",
                    "name": "",
                    "codec": "",
                    "priv": b"",
                    "enc": [],
                }
                while f.tell() < eend:
                    i3 = r.eid()
                    s3 = r.size()
                    if i3 == _TRACK_NUMBER:
                        t["number"] = r.u(s3)
                    elif i3 == _TRACK_TYPE:
                        t["type"] = r.u(s3)
                    elif i3 == _TRACK_LANG:
                        t["lang"] = r.text(s3, "ascii")
                    elif i3 == _TRACK_NAME:
                        t["name"] = r.text(s3)
                    elif i3 == _TRACK_CODEC:
                        t["codec"] = r.text(s3, "ascii")
                    elif i3 == _TRACK_PRIVATE:
                        t["priv"] = r._bytes(s3)
                    elif i3 == _TRACK_ENC:
                        eend2 = f.tell() + s3
                        while f.tell() < eend2:
                            i4 = r.eid()
                            s4 = r.size()
                            # ContentEncoding: order/type/scope/algo/settings
                            eend3 = f.tell() + s4
                            order, typ, scope, algo, settings = 0, 0, 1, -1, b""
                            while f.tell() < eend3:
                                i5 = r.eid()
                                s5 = r.size()
                                if i5 == 0x5051:
                                    order = r.u(s5)
                                elif i5 == 0x53AB:
                                    typ = r.u(s5)
                                elif i5 == 0x53AC:
                                    scope = r.u(s5)
                                elif i5 == 0x53B8:  # ContentCompression
                                    cend = f.tell() + s5
                                    while f.tell() < cend:
                                        i6 = r.eid()
                                        s6 = r.size()
                                        if i6 == 0x53B9:
                                            algo = r.u(s6)
                                        elif i6 == 0x53BA:
                                            settings = r._bytes(s6)
                                        else:
                                            r.skip(s6)
                                else:
                                    r.skip(s5)
                            t["enc"].append((order, typ, scope, algo, settings))
                        t["enc"].sort()
                    else:
                        r.skip(s3)
                if t["number"]:
                    tracks[t["number"]] = t
            return scale, tracks
        else:
            if sz < 0:
                raise FastReadError(
                    tr("segment without size and without Tracks at start")
                )
            r.skip(sz)
    raise FastReadError(tr("tracks not found"))


def _decode_payload(data, enc_list):
    for _order, typ, scope, algo, settings in enc_list:
        if typ != 0 or not (scope & 1):
            continue  # solo compresion que afecte a los bloques
        if algo == 3:  # header stripping: anteponer los bytes quitados
            data = settings + data
        elif algo == 0:  # zlib
            try:
                data = zlib.decompress(data)
            except Exception:
                raise FastReadError(tr("unreadable zlib compression"))
        elif algo == -1:
            continue
        else:
            raise FastReadError(tr("unsupported compression (mode {mode})", mode=algo))
    return data


def _read_block_payload(r, end, want, tc_ms, scale):
    """Lee UN bloque (SimpleBlock o Block ya posicionado tras el tamano).

    Devuelve (track, inicio_ms, payload|None). payload None = no es la pista.
    """
    f = r.f
    first = r._bytes(1)[0]
    ln = _vlen(first)
    if ln == 0:
        raise FastReadError(tr("corrupt block"))
    track = first & (0xFF >> ln)
    for _ in range(ln - 1):
        track = (track << 8) | r._bytes(1)[0]
    if track != want:
        f.seek(end, os.SEEK_SET)
        return track, 0, None
    tcode = r.s16()
    flags = r._bytes(1)[0]
    if flags & 6:
        raise FastReadError(tr("laced block on requested track"))
    start = tc_ms + tcode * scale // 1000000
    data = f.read(end - f.tell())
    return track, start, data


def fast_extract(mkv_path, track_number, on_pct=None):
    """Extrae una pista de subtitulos sin leer el archivo entero.

    Devuelve (extension ".ass"/".srt", texto_completo). Lanza FastReadError
    ante cualquier anomalia para que el llamante use mkvextract.
    on_pct(0..100) informa del avance en bytes leidos.
    """
    total = os.path.getsize(mkv_path)
    last_pct = [-1]

    def progress(f):
        if on_pct and total > 0:
            p = min(100, f.tell() * 100 // total)
            if p != last_pct[0]:
                last_pct[0] = p
                try:
                    on_pct(p)
                except Exception:
                    pass

    with open(mkv_path, "rb", buffering=4096) as fo:
        r = _R(fo)
        if r.eid() != _EBML:
            raise FastReadError(tr("not a valid EBML"))
        r.skip(r.size())
        if r.eid() != _SEGMENT:
            raise FastReadError(tr("Matroska segment not found"))
        seg_size = r.size()
        seg_start = fo.tell()
        seg_end = seg_start + seg_size if seg_size >= 0 else total

        scale, tracks = _read_header(r, seg_end)
        t = tracks.get(track_number)
        if t is None:
            raise FastReadError(
                tr("track number {number} does not exist", number=track_number)
            )
        codec = t["codec"]
        if codec in ("S_TEXT/ASS", "S_TEXT/SSA"):
            ext = ".ass"
        elif codec in ("S_TEXT/UTF8", "S_TEXT/SRT", "S_TEXT/ASCII"):
            ext = ".srt"
        else:
            raise FastReadError(
                tr(
                    "codec {codec} not supported by fast reader",
                    codec=codec,
                )
            )

        cues = []  # (inicio, fin|None, texto)
        fo.seek(seg_start, os.SEEK_SET)
        last_pos = -1
        while fo.tell() < seg_end:
            if fo.tell() <= last_pos:
                raise FastReadError(tr("no progress while scanning"))
            last_pos = fo.tell()
            eid = r.eid()
            if eid is None:
                break
            sz = r.size()
            if eid != Cluster:
                if sz < 0:
                    break
                r.skip(sz)
                progress(fo)
                continue
            cend = fo.tell() + sz if sz >= 0 else seg_end
            tc = 0
            while fo.tell() < cend:
                i2 = r.eid()
                if i2 is None:
                    break
                s2 = r.size()
                bend = fo.tell() + s2
                if i2 == _TIMECODE:
                    tc = r.u(s2)
                elif i2 == _SIMPLE:
                    _tr, start, data = _read_block_payload(
                        r, bend, track_number, tc * scale // 1000000, scale
                    )
                    if data is not None:
                        cues.append([start, None, _decode_payload(data, t["enc"])])
                    fo.seek(bend, os.SEEK_SET)
                elif i2 == _GROUP:
                    dur = None
                    # dos pasadas: Block puede venir antes que BlockDuration
                    subs = []
                    while fo.tell() < bend:
                        c2 = r.eid()
                        cs = r.size()
                        cend2 = fo.tell() + cs
                        if c2 == _BLOCK:
                            _tr, start, data = _read_block_payload(
                                r, cend2, track_number, tc * scale // 1000000, scale
                            )
                            if data is not None:
                                subs.append([start, data])
                            fo.seek(cend2, os.SEEK_SET)
                        elif c2 == _DURATION:
                            dur = r.u(cs) * scale // 1000000
                        else:
                            r.skip(cs)
                    for start, data in subs:
                        if dur is None:
                            end = None  # sin BlockDuration: se rellena abajo
                        else:
                            # Igual que mkvextract: fin = inicio + duracion,
                            # aunque sea 0 (fin == inicio, no se inventa nada)
                            end = start + dur
                        cues.append([start, end, _decode_payload(data, t["enc"])])
                    fo.seek(bend, os.SEEK_SET)
                else:
                    r.skip(s2)
            progress(fo)
        if on_pct:
            try:
                on_pct(100)
            except Exception:
                pass

    if not cues:
        raise FastReadError(tr("no blocks found for that track"))

    # Orden de fichero (el del muxado), determinista. Nota: puede diferir
    # del orden de mkvextract en archivos patologicos (karaokes con clusters
    # desordenados que mkvextract parece leer via Cues): no importa, el
    # comparador alinea por contenido, no por posicion.
    # Fines que faltan: hasta el siguiente inicio EN TIEMPO; ultimo +2 s.
    by_time = sorted(range(len(cues)), key=lambda i: cues[i][0])
    next_start = {}
    for k, i in enumerate(by_time):
        nxt = cues[by_time[k + 1]][0] if k + 1 < len(by_time) else None
        next_start[i] = nxt
    for i, c in enumerate(cues):
        if c[1] is None:
            nxt = next_start[i]
            if nxt is None or nxt <= c[0]:
                nxt = c[0] + 2000
            c[1] = nxt

    if ext == ".ass":
        try:
            header = t["priv"].decode("utf-8-sig")
        except UnicodeDecodeError:
            header = t["priv"].decode("utf-8", errors="replace")
        head, tail = _split_ass_header(header)
        out = [head]
        for start, end, data in cues:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("utf-8", errors="replace")
            parts = text.split(",", 8)
            if len(parts) < 9:
                raise FastReadError(tr("ASS event with unexpected format"))
            # payload: ReadOrder,Layer,Style,Name,ML,MR,MV,Effect,Texto
            out.append(
                f"Dialogue: {parts[1]},{_ass_ts(start)},"
                f"{_ass_ts(end)},{','.join(parts[2:])}\n"
            )
        out.append(tail)
        return ext, "".join(out)

    out = []
    for n, (start, end, data) in enumerate(cues, 1):
        try:
            text = data.decode("utf-8").replace("\r\n", "\n").strip()
        except UnicodeDecodeError:
            text = data.decode("utf-8", errors="replace").strip()
        out.append(f"{n}\n{_srt_ts(start)} --> {_srt_ts(end)}\n{text}\n\n")
    return ext, "".join(out)
