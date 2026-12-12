"""Comparador en batch (vendored) — UI pywebview + motor local.

Origen: proyecto externo Comparador de subtitulos, vendorizado bajo
packages/.../Compare/engine/ + web/. Esta capa anade sesion multi-batch
(--session) y decisiones de sustitucion (--result) para la GUI principal.
Sin args se comporta como la app original (dos paneles vacios).
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
if getattr(sys, "frozen", False):
    # Frozen second executable: resources live next to the exe.
    _HERE = os.path.dirname(os.path.abspath(sys.executable))
_ENGINE = os.path.join(_HERE, "engine")
if _ENGINE not in sys.path:
    sys.path.insert(0, _ENGINE)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import webview
except ImportError:
    webview = None

import compar
from compar import Options

try:
    from packages.Tabs.SubtitleTab.Widgets.Compare.engine.mkv_sparse import (
        FastReadError,
        fast_extract,
    )
    from packages.Tabs.SubtitleTab.Widgets.Compare.engine.mkv_tools import (
        extract_track_progress,
        find_exe,
        list_sub_tracks,
        resolve_tid,
        track_label,
    )
    from packages.Tabs.SubtitleTab.Widgets.Compare.engine.subs import (
        format_ms,
        parse_sub_file,
    )
except ImportError:
    from mkv_sparse import FastReadError, fast_extract
    from mkv_tools import (
        extract_track_progress,
        find_exe,
        list_sub_tracks,
        resolve_tid,
        track_label,
    )
    from subs import format_ms, parse_sub_file

BASE_DIR = _HERE
WEB_DIR = os.path.join(BASE_DIR, "web")

SUB_EXTS = (".ass", ".ssa", ".srt", ".vtt")
ALL_EXTS = (".mkv",) + SUB_EXTS

CACHE_DIR = os.path.join(tempfile.gettempdir(), "comparador_subs_cache")
CACHE_TTL_DAYS = 7
CACHE_MAX_FILES = 1000


def cleanup_cache():
    """Drop stale extractions and cap the total. Return (removed, mb)."""
    if not os.path.isdir(CACHE_DIR):
        return 0, 0.0
    n, freed = 0, 0
    entries = []
    for f in os.listdir(CACHE_DIR):
        fp = os.path.join(CACHE_DIR, f)
        try:
            if not os.path.isfile(fp):
                continue
            entries.append((os.path.getmtime(fp), fp))
        except OSError:
            pass
    now = time.time()
    for mtime, fp in entries:
        try:
            stale_days = 1 if fp.endswith(".part") else CACHE_TTL_DAYS
            if now - mtime < stale_days * 86400:
                continue
            freed += os.path.getsize(fp)
            os.remove(fp)
            n += 1
        except OSError:
            pass
    try:
        remaining = sorted((m, p) for m, p in entries if os.path.isfile(p))
        for _, fp in remaining[:-CACHE_MAX_FILES]:
            try:
                freed += os.path.getsize(fp)
                os.remove(fp)
                n += 1
            except OSError:
                pass
    except OSError:
        pass
    return n, freed / 1048576


def cache_info():
    n, size = 0, 0
    if os.path.isdir(CACHE_DIR):
        for f in os.listdir(CACHE_DIR):
            fp = os.path.join(CACHE_DIR, f)
            try:
                if os.path.isfile(fp) and not f.endswith(".part"):
                    n += 1
                    size += os.path.getsize(fp)
            except OSError:
                pass
    return {"files": n, "mb": round(size / 1048576, 1)}


def ext_for_codec(codec_id):
    return ".ass" if "ASS" in (codec_id or "") else ".srt"


def is_mkv(path):
    return os.path.splitext(path)[1].lower() == ".mkv"


def is_sub(path):
    return os.path.splitext(path)[1].lower() in SUB_EXTS


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def matches_lang(basename, filt):
    f = (filt or "").strip().lower()
    if f in ("", "todas", "todos", "*", "all"):
        return True
    return f in basename.lower()


def _drop_cache_file(dest):
    try:
        if os.path.isfile(dest):
            os.remove(dest)
    except OSError:
        pass


def load_session_file(path):
    """Read GUI session.json with schema checks (raise ValueError)."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    raw_batches = data.get("batches", [])
    if not isinstance(raw_batches, list):
        raise ValueError("session.json: 'batches' must be a list.")
    out = []
    for b in raw_batches:
        if not isinstance(b, dict):
            raise ValueError("session.json: each batch must be an object.")
        videos = b.get("videos", [])
        externals = b.get("externals", [])
        if isinstance(videos, (str, bytes)) or isinstance(externals, (str, bytes)):
            raise ValueError("session.json: 'videos'/'externals' must be lists.")
        ref = b.get("internal_ref") or {}
        if not isinstance(ref, dict):
            raise ValueError("session.json: 'internal_ref' must be an object.")
        out.append(
            {
                "key": str(b.get("key", b.get("label", "?"))),
                "label": str(b.get("label", "?")),
                "lang": str(b.get("lang", "")),
                "videos": [str(p) for p in videos],
                "externals": [str(p) for p in externals],
                "internal_ref": ref,
            }
        )
    return {"batches": out, "options": data.get("options", {})}


class EpisodeResult:
    def __init__(self, short, pairs=None, stats=None, error=None, warn=None):
        self.short = short
        self.pairs = pairs or []
        self.stats = stats or {}
        self.error = error
        self.warn = warn
        self.tid = None
        self.track = None


def tokens_from_ops(plain, ops, side):
    """Convierte opcodes a [[texto, cambiado]]."""
    toks = re.split(r"(\s+)", plain)
    out = []
    for tag, a1, a2, b1, b2 in ops:
        if side == 0:
            chunk = "".join(toks[a1:a2])
        else:
            chunk = "".join(toks[b1:b2])
        if chunk:
            out.append([chunk, tag != "equal"])
    return out


def pair_to_dict(p):
    def side(cue, num, tokens):
        if cue is None:
            return None
        hdr = f"#{num}  {format_ms(cue.start)} --> {format_ms(cue.end)}"
        return {"num": num, "hdr": hdr, "tokens": tokens}

    if p.kind == "modified" and p.word_ops is not None:
        ta = tokens_from_ops(p.a.plain, p.word_ops, 0)
        tb = tokens_from_ops(p.b.plain, p.word_ops, 1)
    else:
        ta = [[p.a.plain, False]] if p.a else None
        tb = [[p.b.plain, False]] if p.b else None
    delta = None
    if p.time_diff:
        delta = f"[\u0394 {compar.delta_str(p.d_start)} / " f"{compar.delta_str(p.d_end)}]"
    return {
        "kind": p.kind,
        "a": side(p.a, (p.a_idx + 1) if p.a_idx is not None else 0, ta),
        "b": side(p.b, (p.b_idx + 1) if p.b_idx is not None else 0, tb),
        "tdiff": p.time_diff,
        "delta": delta,
    }


def ep_to_dict(r):
    d = {"short": r.short, "error": r.error, "warn": r.warn}
    if r.tid is not None:
        d["tid"] = r.tid
    if r.track:
        d["track"] = {
            "id": r.track.get("id"),
            "language": r.track.get("language") or "",
            "name": r.track.get("name") or "",
            "codec": r.track.get("codec") or "",
            "codec_id": r.track.get("codec_id") or "",
            "default": bool(r.track.get("default")),
            "forced": bool(r.track.get("forced")),
        }
    if not r.error:
        d["summary"] = compar.summary_line(r.stats)
        d["equalCount"] = r.stats.get("equal", 0)
        d["total"] = r.stats.get("total", 0)
        d["diffCount"] = r.stats.get("diff", 0)
        d["pairs"] = [pair_to_dict(p) for p in r.pairs]
    return d


class Api:
    def __init__(self):
        self.paths_a = []
        self.paths_b = []
        self.lang_a = "spa"
        self.lang_b = "spa"
        self.chosen_track = None
        self.last_tracks = []
        self.last_mkv = ""
        self._window = None
        self._session = None
        self._lock = threading.Lock()
        self._extract_sema = threading.Semaphore(4)
        # Multi-batch (GUI principal): key -> {label, lang, ...}.
        self._batches = {}
        self._active_key = None
        self._batch_order = []
        self._result_path = None

    # -- sesion multi-batch -------------------------------------------
    def load_batches(self, batches, result_path=None):
        """Precarga batches desde session.json. A=videos, B=externas."""
        self._result_path = result_path
        self._batches = {}
        self._batch_order = []
        for b in batches:
            key = str(b["key"])
            self._batches[key] = {
                "label": b["label"],
                "lang": b.get("lang", ""),
                "paths_a": list(b.get("videos", [])),
                "paths_b": list(b.get("externals", [])),
                "chosen_track": None,
                "chosen_tid": (b.get("internal_ref") or {}).get("id"),
                "session": None,
            }
            self._batch_order.append(key)
        if self._batch_order:
            self.ui_select_batch(self._batch_order[0])
        return {"batches": self.ui_batches()}

    def ui_batches(self):
        out = []
        for key in self._batch_order:
            b = self._batches[key]
            out.append(
                {
                    "key": key,
                    "label": b["label"],
                    "lang": b.get("lang", ""),
                    "countA": len(b.get("paths_a", [])),
                    "countB": len(b.get("paths_b", [])),
                    "active": key == self._active_key,
                }
            )
        return out

    def _stash_active(self):
        if self._active_key and self._active_key in self._batches:
            b = self._batches[self._active_key]
            b["paths_a"] = list(self.paths_a)
            b["paths_b"] = list(self.paths_b)
            b["chosen_track"] = self.chosen_track
            b["session"] = self._session

    def ui_select_batch(self, key):
        key = str(key)
        if key not in self._batches:
            return {"error": f"Batch desconocido: {key}"}
        with self._lock:
            self._stash_active()
            b = self._batches[key]
            self._active_key = key
            self.paths_a = list(b.get("paths_a", []))
            self.paths_b = list(b.get("externals", b.get("paths_b", [])))
            # lists kept under both names for web compat
            b["paths_b"] = list(self.paths_b)
            self.chosen_track = b.get("chosen_track")
            self._session = b.get("session")
            # Auto-pick TID de referencia si viene en session.json.
            wanted = b.get("chosen_tid")
            if wanted is not None and self.chosen_track is None:
                try:
                    wanted_id = int(wanted)
                except (TypeError, ValueError):
                    wanted_id = None
                mkv = next((p for p in self.paths_a if is_mkv(p)), None) if wanted_id is not None else None
                if mkv:
                    subs, err = list_sub_tracks(mkv)
                    if not err and subs:
                        for t in subs:
                            if t["id"] == wanted_id:
                                self.chosen_track = t
                                self.last_tracks = subs
                                self.last_mkv = mkv
                                b["chosen_track"] = t
                                break
        st = self.ui_state()
        st["batches"] = self.ui_batches()
        return st

    # -- estado --------------------------------------------------------
    def _items(self, paths):
        return [{"name": os.path.basename(p), "mkv": is_mkv(p)} for p in paths]

    def _tools_warn(self):
        mm = find_exe("mkvmerge.exe")
        me = find_exe("mkvextract.exe")
        if not mm:
            return "mkvmerge not found — install MKVToolNix"
        if not me:
            return "mkvmerge ok, but mkvextract missing (install MKVToolNix)"
        return ""

    def track_label_text(self):
        if self.chosen_track:
            return track_label(self.chosen_track)
        return "Sin elegir (obligatorio si hay .mkv)"

    def ui_state(self):
        return {
            "a": self._items(self.paths_a),
            "b": self._items(self.paths_b),
            "langA": self.lang_a,
            "langB": self.lang_b,
            "trackLabel": self.track_label_text(),
            "hasTrack": self.chosen_track is not None,
            "toolsWarn": self._tools_warn(),
            "batches": self.ui_batches(),
            "activeBatch": self._active_key,
        }

    def _panel(self, side):
        return self.paths_a if side == "a" else self.paths_b

    def _apply_files(self, side, files):
        filt = self.lang_a if side == "a" else self.lang_b
        panel = self._panel(side)
        added, ignored = 0, 0
        for f in files:
            if is_sub(f) and not matches_lang(os.path.basename(f), filt):
                ignored += 1
                continue
            if f not in panel:
                panel.append(f)
                added += 1
        st = self.ui_state()
        st.update({"added": added, "ignored": ignored})
        return st

    def ingest(self, side, paths):
        """Entrada por arrastrar y soltar (rutas completas)."""
        files = []
        for p in paths:
            if not p or not os.path.exists(p):
                continue
            if os.path.isdir(p):
                for f in sorted(os.listdir(p), key=natural_key):
                    fp = os.path.join(p, f)
                    if os.path.isfile(fp) and os.path.splitext(f)[1].lower() in ALL_EXTS:
                        files.append(fp)
            elif os.path.isfile(p):
                if os.path.splitext(p)[1].lower() in ALL_EXTS:
                    files.append(p)
        return self._apply_files(side, files)

    def ui_drives(self):
        import string

        drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")]
        return {"drives": drives, "home": os.path.expanduser("~")}

    def ui_browse(self, path):
        try:
            with os.scandir(path) as it:
                entries = list(it)
        except OSError as e:
            return {"error": str(e)}
        dirs, files = [], []
        for e in entries:
            try:
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                dirs.append(e.name)
            elif os.path.splitext(e.name)[1].lower() in ALL_EXTS:
                files.append(e.name)
        dirs.sort(key=natural_key)
        files.sort(key=natural_key)
        ap = os.path.abspath(path)
        parent = os.path.dirname(ap) if os.path.dirname(ap) != ap else None
        return {"path": ap, "parent": parent, "dirs": dirs, "files": files}

    def ui_browse_add(self, side, paths):
        files = []
        for p in paths or []:
            np = os.path.normpath(p) if isinstance(p, str) else p
            if os.path.isfile(np) and os.path.splitext(np)[1].lower() in ALL_EXTS:
                files.append(np)
        return self._apply_files(side, files)

    def ui_remove(self, side, indices):
        panel = self._panel(side)
        for i in sorted((int(x) for x in indices), reverse=True):
            if 0 <= i < len(panel):
                del panel[i]
        return self.ui_state()

    def ui_move(self, side, indices, delta):
        panel = self._panel(side)
        sel = sorted(int(x) for x in indices)
        sel = [i for i in sel if 0 <= len(panel) - 1 >= i >= 0]
        if not sel:
            return self.ui_state()
        d = int(delta)
        if d < 0 and sel[0] == 0:
            return self.ui_state()
        if d > 0 and sel[-1] == len(panel) - 1:
            return self.ui_state()
        order = sel if d < 0 else list(reversed(sel))
        for i in order:
            j = i + d
            panel[i], panel[j] = panel[j], panel[i]
        return self.ui_state()

    def ui_sort(self, side):
        panel = self._panel(side)
        panel.sort(key=lambda p: natural_key(os.path.basename(p)))
        return self.ui_state()

    def ui_clear(self, side):
        self._panel(side).clear()
        return self.ui_state()

    def ui_set_lang(self, side, lang):
        if side == "a":
            self.lang_a = lang
        else:
            self.lang_b = lang
        return {"ok": True}

    def ui_ready(self):
        threading.Thread(target=self._bind_retry, daemon=True).start()
        return {"dnd": "pending"}

    def _bind_retry(self):
        try:
            mode = bind_drops(self._window, self)
            for _ in range(20):
                if mode.startswith("ok"):
                    break
                time.sleep(0.5)
                mode = bind_drops(self._window, self)
            if mode == "retry":
                mode = bind_drops(self._window, self, force_fallback=True)
            print(f"[dnd] modo: {mode}", flush=True)
        except Exception as e:
            print(f"[dnd] error: {e}", flush=True)

    # -- pista mkv ------------------------------------------------------
    def _first_mkv(self):
        for p in self.paths_a + self.paths_b:
            if is_mkv(p):
                return p
        return None

    def ui_tracks(self):
        mkv = self._first_mkv()
        if not mkv:
            return {"error": "Añade primero al menos un .mkv a algún panel."}
        subs, err = list_sub_tracks(mkv)
        if err:
            return {"error": err}
        if not subs:
            return {"error": "Ese mkv no tiene pistas de subtítulos."}
        self.last_tracks = subs
        self.last_mkv = mkv
        cur = self.chosen_track.get("id") if self.chosen_track else None
        return {
            "mkv": os.path.basename(mkv),
            "tracks": [{**t, "label": track_label(t)} for t in subs],
            "current": cur,
        }

    def ui_set_track(self, tid):
        for t in self.last_tracks:
            if t["id"] == int(tid):
                self.chosen_track = t
                break
        return self.ui_state()

    # -- sesion de comparacion -------------------------------------------
    def _validate(self):
        a, b = self.paths_a, self.paths_b
        if not a or not b:
            return {"error": "Necesitas archivos en ambos paneles."}
        n = min(len(a), len(b))
        confirm = None
        if len(a) != len(b):
            confirm = (
                f"Panel A tiene {len(a)} filas y B tiene {len(b)}. "
                f"Se compararán las {n} primeras parejas por orden. ¿Continuar?"
            )
        if any(is_mkv(p) for p in a[:n] + b[:n]) and not self.chosen_track:
            return {"error": "Hay .mkv pero no elegiste pista.", "needTrack": True}
        return {"ok": True, "confirm": confirm, "n": n}

    def ui_validate(self, opts):
        return self._validate()

    def ui_begin(self, opts):
        v = self._validate()
        if v.get("error"):
            return v
        n = v["n"]
        pairs = list(zip(self.paths_a[:n], self.paths_b[:n]))
        try:
            tol = max(0, int(opts.get("tol", 500) or 0))
        except (TypeError, ValueError):
            return {"error": "Tolerancia no válida (tiene que ser un número)"}
        opt = Options(
            bool(opts.get("fmt", True)),
            bool(opts.get("ws", False)),
            bool(opts.get("num", True)),
            tol,
        )
        self._session = {
            "pairs": pairs,
            "opt": opt,
            "cache": {},
            "loading": set(),
            "bulk_running": False,
            "bulk_ready": [],
            "progress": {},
            "gen": {},
            "replace": {},
            "fast": bool(opts.get("fast", True)),
        }
        if self._active_key and self._active_key in self._batches:
            self._batches[self._active_key]["session"] = self._session
        shorts = [
            f"{i + 1:02d} · {os.path.basename(pa)}  ↔  {os.path.basename(pb)}"
            for i, (pa, pb) in enumerate(pairs)
        ]
        return {"pairs": shorts}

    # -- carga bajo demanda (hilo secundario + polling desde JS) ---------
    def _cache_dest(self, mkv_path, tid, track):
        st = os.stat(mkv_path)
        codec = (track.get("codec_id") or "") if track else ""
        key = "|".join(
            [os.path.abspath(mkv_path), str(st.st_size), str(st.st_mtime_ns), str(tid), codec]
        )
        name = hashlib.sha1(key.encode("utf-8")).hexdigest()
        return os.path.join(CACHE_DIR, name + ext_for_codec(codec))

    def _cache_valid(self, dest):
        try:
            return os.path.isfile(dest) and (time.time() - os.path.getmtime(dest)) < (
                CACHE_TTL_DAYS * 86400
            )
        except OSError:
            return False

    def _load_cues(self, path, on_stage=None, use_fast=True):
        """Devuelve (cues|None, error|None, aviso|None, track|None)."""
        if is_mkv(path):
            tid, warn0, err, track = resolve_tid(path, self.chosen_track)
            if err:
                return None, err, None, None
            fb_warn = None
            try:
                os.makedirs(CACHE_DIR, exist_ok=True)
                dest = self._cache_dest(path, tid, track)
            except OSError as e:
                return None, f"No se pudo preparar la caché: {e}", None, None
            if self._cache_valid(dest):
                try:
                    os.utime(dest, None)
                except OSError:
                    pass
                if on_stage:
                    on_stage("cache", 100)
            else:
                if use_fast:
                    fb_text = None
                    try:
                        if on_stage:
                            on_stage("extract", 0)
                        num = int((track or {}).get("number") or 0)
                        if not num:
                            raise FastReadError("pista sin número válido")
                        _ext, fb_text = fast_extract(
                            path,
                            num,
                            on_pct=(
                                lambda p, _f=on_stage: _f("extract", p) if _f else None
                            ),
                        )
                    except FastReadError as e:
                        print(
                            f"[rapido] {os.path.basename(path)}: {e}; usando mkvextract",
                            flush=True,
                        )
                        fb_warn = f"Lector rápido no pudo ({e}); usando mkvextract"
                    except Exception as e:
                        print(
                            f"[rapido] {os.path.basename(path)}: fallo inesperado ({e}); "
                            "usando mkvextract",
                            flush=True,
                        )
                        fb_warn = f"Lector rápido falló ({e}); usando mkvextract"
                    if fb_text is not None:
                        try:
                            tmp = dest + ".part"
                            with open(tmp, "w", encoding="utf-8") as f:
                                f.write(fb_text)
                            os.replace(tmp, dest)
                        except OSError as e:
                            return None, f"No se pudo guardar en caché: {e}", None, None
                if not self._cache_valid(dest):
                    if on_stage:
                        on_stage("extract", 0)

                    def _pct(p, _f=on_stage):
                        try:
                            _f("extract", p)
                        except Exception:
                            pass

                    tmp = dest + ".part"
                    err = extract_track_progress(
                        path, tid, tmp, on_pct=_pct if on_stage else None
                    )
                    if err:
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
                        return None, err, None, None
                    try:
                        os.replace(tmp, dest)
                    except OSError as e:
                        return None, f"No se pudo guardar en caché: {e}", None, None
                    fb_warn = None
            warn = "; ".join(w for w in (warn0, fb_warn) if w) or None
            try:
                if on_stage:
                    on_stage("parse", -1)
                cues = parse_sub_file(dest)
            except Exception as e:
                _drop_cache_file(dest)
                return None, f"No se pudo leer la pista extraída: {e}", None, None
            if not cues:
                _drop_cache_file(dest)
                return None, "La pista extraída no tiene diálogos", None, None
            return cues, None, warn, track
        try:
            if on_stage:
                on_stage("parse", -1)
            cues = parse_sub_file(path)
        except Exception as e:
            return None, f"No se pudo leer: {e}", None, None
        if not cues:
            return None, "Sin diálogos", None, None
        return cues, None, None, None

    def _compute(self, s, idx):
        pa, pb = s["pairs"][idx]
        short = f"{idx + 1:02d} · {os.path.basename(pa)}  ↔  {os.path.basename(pb)}"

        def stage_a(stage, pct):
            with self._lock:
                if self._session is s:
                    s["progress"][idx] = {"stage": stage, "pct": pct}

        def stage_b(stage, pct):
            if stage == "extract" and pct is not None and pct >= 0:
                pct = 50 + pct // 2
            with self._lock:
                if self._session is s:
                    s["progress"][idx] = {"stage": stage, "pct": pct}

        try:
            use_fast = s.get("fast", True)
            ca, ea, wa, ta = self._load_cues(pa, on_stage=stage_a, use_fast=use_fast)
            if ea is None:
                cb, eb, wb, _tb = self._load_cues(pb, on_stage=stage_b, use_fast=use_fast)
            else:
                cb, eb, wb, _tb = None, None, None, None
            if ea:
                return EpisodeResult(short, error=f"A: {ea}")
            if eb:
                return EpisodeResult(short, error=f"B: {eb}")
            warn = "; ".join(w for w in (wa, wb) if w) or None
            with self._lock:
                if self._session is s:
                    s["progress"][idx] = {"stage": "align", "pct": -1}
            aligned = compar.align(ca, cb, s["opt"])
            res = EpisodeResult(short, aligned, compar.stats(aligned), warn=warn)
            # TID interna resuelta (solo lado .mkv): para heredar props al sustituir.
            if is_mkv(pa) and ta:
                res.tid = ta.get("id")
                res.track = ta
            elif is_mkv(pb) and _tb:
                res.tid = _tb.get("id")
                res.track = _tb
            return res
        except Exception as e:
            return EpisodeResult(short, error=f"Fallo interno: {e}")
        finally:
            with self._lock:
                s["loading"].discard(idx)
                s["progress"].pop(idx, None)

    def _bg_load(self, s, idx, gen):
        with self._extract_sema:
            try:
                res = self._compute(s, idx)
            except Exception as e:
                try:
                    pa, pb = s["pairs"][idx]
                    short = f"{idx + 1:02d} · {os.path.basename(pa)}  ↔  {os.path.basename(pb)}"
                except Exception:
                    short = f"{idx + 1:02d} · …"
                res = EpisodeResult(short, error=f"Internal failure: {e}")
        with self._lock:
            if self._session is not s:
                return
            if s["gen"].get(idx, 0) != gen:
                return
            s["cache"][idx] = res
            s["bulk_ready"].append(idx)

    def ui_request(self, idx, force=False):
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": "Índice de capítulo no válido"}
        s = self._session
        if not s:
            return {"error": "Sin sesión"}
        with self._lock:
            if not force and idx in s["cache"]:
                return {"status": "ready"}
            if idx in s["loading"]:
                return {"status": "pending"}
            if force:
                s["cache"].pop(idx, None)
                s["gen"][idx] = s["gen"].get(idx, 0) + 1
            s["loading"].add(idx)
            gen = s["gen"].get(idx, 0)
        threading.Thread(target=self._bg_load, args=(s, idx, gen), daemon=True).start()
        return {"status": "pending"}

    def ui_get(self, idx):
        s = self._session
        if not s:
            return {"status": "none"}
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"status": "none", "error": "Índice no válido"}
        if idx in s["cache"]:
            d = ep_to_dict(s["cache"][idx])
            d["replace"] = bool(s.get("replace", {}).get(idx, False))
            return {"status": "ready", "ep": d}
        return {"status": "pending"}

    def ui_progress(self, idx):
        s = self._session
        if not s:
            return {"stage": None, "pct": -1}
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"stage": None, "pct": -1}
        with self._lock:
            return dict(s["progress"].get(idx, {"stage": None, "pct": -1}))

    def ui_cache_info(self):
        return cache_info()

    def ui_cache_clear(self):
        n, size = 0, 0
        if os.path.isdir(CACHE_DIR):
            for f in os.listdir(CACHE_DIR):
                fp = os.path.join(CACHE_DIR, f)
                try:
                    if os.path.isfile(fp):
                        sz = os.path.getsize(fp)
                        os.remove(fp)
                        size += sz
                        n += 1
                except OSError:
                    pass
        with self._lock:
            if self._session:
                self._session["cache"].clear()
        return {"cleared": n, "mb": round(size / 1048576, 1)}

    def ui_all(self):
        s = self._session
        if not s:
            return {"error": "Sin sesión"}
        with self._lock:
            if s["bulk_running"]:
                return {"started": False}
            missing = [i for i in range(len(s["pairs"])) if i not in s["cache"]]
            if not missing:
                return {"started": False}
            s["bulk_running"] = True
            s["bulk_ready"] = []
        threading.Thread(target=self._bg_all, args=(missing,), daemon=True).start()
        return {"started": True}

    def _bg_all(self, missing):
        s = self._session
        if not s:
            return
        try:
            for idx in missing:
                with self._lock:
                    if self._session is not s:
                        return
                    if idx in s["cache"] or idx in s["loading"]:
                        continue
                    s["loading"].add(idx)
                    gen = s["gen"].get(idx, 0)
                self._bg_load(s, idx, gen)
        finally:
            with self._lock:
                if self._session is s:
                    s["bulk_running"] = False

    def ui_bulk(self):
        s = self._session
        if not s:
            return {"running": False, "done": 0, "total": 0, "ready": []}
        with self._lock:
            ready = list(s["bulk_ready"])
            s["bulk_ready"] = []
            done = len(s["cache"])
            running = s["bulk_running"]
            total = len(s["pairs"])
        return {"running": running, "done": done, "total": total, "ready": ready}

    # -- sustitucion ------------------------------------------------------
    def ui_set_replace(self, idx, replace):
        s = self._session
        if not s:
            return {"error": "Sin sesión"}
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return {"error": "Índice no válido"}
        with self._lock:
            s.setdefault("replace", {})[idx] = bool(replace)
        return {"ok": True, "replace": bool(replace)}

    def ui_replace_all(self, replace):
        s = self._session
        if not s:
            return {"error": "Sin sesión"}
        with self._lock:
            rep = s.setdefault("replace", {})
            count = 0
            for idx, res in s.get("cache", {}).items():
                if res.error:
                    continue
                if (res.stats.get("diff", 0) or 0) > 0:
                    rep[idx] = bool(replace)
                    if replace:
                        count += 1
            if not replace:
                rep.clear()
            pending = len(s.get("pairs", [])) - len(s.get("cache", {}))
        out = {"ok": True, "marked": count if replace else 0, "pending": max(pending, 0)}
        if replace and pending > 0:
            out["warn"] = f"{pending} episodes not compared yet (press Comparar todo)."
        return out

    def ui_get_replace(self):
        s = self._session
        if not s:
            return {"replace": {}}
        with self._lock:
            return {"replace": {str(k): bool(v) for k, v in s.get("replace", {}).items()}}

    def ui_apply_replace(self):
        """Dump result.json with marked decisions. Never muxes."""
        if not self._result_path:
            return {"error": "Missing result path (--result absent)."}
        if not _valid_result_path(self._result_path):
            return {"error": "Refusing to write outside CompareSessions dir."}
        decisions = []
        batches = self._batch_order or [None]
        seen = []
        self._stash_active()
        for key in batches:
            if key is None:
                s = self._session
                b = None
            else:
                b = self._batches.get(key)
                if not b:
                    continue
                s = b.get("session")
            if not s:
                continue
            seen.append((key, b, s))
        for key, b, s in seen:
            pairs = s.get("pairs", [])
            rep = s.get("replace", {})
            for idx, (pa, pb) in enumerate(pairs):
                if not rep.get(idx):
                    continue
                res = s.get("cache", {}).get(idx)
                if res is None or res.error:
                    continue
                track = res.track or {}
                decisions.append(
                    {
                        "batch_key": key,
                        "batch_label": (b or {}).get("label", ""),
                        "video": pa if is_mkv(pa) else (pb if is_mkv(pb) else pa),
                        "external": pb if is_sub(pb) else (pa if is_sub(pa) else pb),
                        "internal_tid": res.tid,
                        "internal_props": {
                            "id": track.get("id"),
                            "language": track.get("language") or "",
                            "name": track.get("name") or "",
                            "codec": track.get("codec") or "",
                            "codec_id": track.get("codec_id") or "",
                            "default": bool(track.get("default")),
                            "forced": bool(track.get("forced")),
                        }
                        if track
                        else None,
                        "stats": res.stats,
                        "index": idx,
                    }
                )
        if len(decisions) > 100000:
            return {"error": "Too many decisions, refusing to write."}
        try:
            tmp = self._result_path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"decisions": decisions}, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self._result_path)
        except OSError as e:
            return {"error": f"Could not write result file: {e}"}
        return {"ok": True, "written": self._result_path, "count": len(decisions)}


def _valid_result_path(path) -> bool:
    """Only allow writes inside the GUI CompareSessions dir."""
    try:
        p = os.path.abspath(path)
        if os.name == "nt":
            appdata = os.environ.get("APPDATA", "")
            base = os.path.abspath(os.path.join(appdata, "MKV Muxing Batch GUI", "CompareSessions"))
        else:
            base = os.path.abspath(
                os.path.expanduser("~/.local/share/MKV Muxing Batch GUI/CompareSessions")
            )
        return p.startswith(base + os.sep)
    except Exception:
        return False


def bind_drops(window, api, force_fallback=False):
    """Arrastre desde el explorador con rutas completas (lado Python)."""
    try:
        from webview.dom import DOMEventHandler
    except ImportError:
        return "error: sin-dom"
    if not hasattr(bind_drops, "_bound"):
        bind_drops._bound = set()
    bound = bind_drops._bound

    def make_handler(side):
        def _refresh_ui():
            for attempt in range(3):
                try:
                    window.evaluate_js("refresh()")
                    return
                except Exception as e:
                    if attempt == 2:
                        print(f"[dnd] no se pudo refrescar: {e}", flush=True)
                    else:
                        time.sleep(1.0)

        def _on_drop(e):
            try:
                files = (e.get("dataTransfer") or {}).get("files") or []
                paths = [
                    f.get("pywebviewFullPath")
                    for f in files
                    if isinstance(f, dict) and f.get("pywebviewFullPath")
                ]
                if paths:
                    api.ingest(side, paths)
                    threading.Thread(target=_refresh_ui, daemon=True).start()
            except Exception:
                pass

        return _on_drop

    for sel, side in (("#lista-a", "a"), ("#lista-b", "b")):
        if side in bound or force_fallback:
            continue
        try:
            el = window.dom.get_element(sel)
            if el is None:
                continue
            el.events.drop += DOMEventHandler(make_handler(side), True, True)
            el.events.dragover += DOMEventHandler(lambda e: None, True, True, debounce=200)
            bound.add(side)
        except Exception:
            pass
    if bound == {"a", "b"}:
        return "ok:a,b"
    if bound and not force_fallback:
        return "retry"

    def _on_drop_doc(e):
        try:
            files = (e.get("dataTransfer") or {}).get("files") or []
            paths = [
                f.get("pywebviewFullPath")
                for f in files
                if isinstance(f, dict) and f.get("pywebviewFullPath")
            ]
            if not paths:
                return
            try:
                side = window.evaluate_js("window.__dropSide") or "a"
            except Exception:
                side = "a"
            if side not in ("a", "b"):
                side = "a"
            api.ingest(side, paths)
            try:
                window.evaluate_js("refresh()")
            except Exception:
                pass
        except Exception:
            pass

    try:
        window.dom.document.events.drop += DOMEventHandler(_on_drop_doc, True, True)
        window.dom.document.events.dragover += DOMEventHandler(
            lambda e: None, True, True, debounce=200
        )
        return "fallback-doc"
    except Exception as ex:
        return f"error: {ex}"


def main():
    parser = argparse.ArgumentParser(description="Comparador de subtítulos en batch")
    parser.add_argument("--session", dest="session", default=None)
    parser.add_argument("--result", dest="result", default=None)
    args = parser.parse_args()

    if webview is None:
        print("Falta pywebview: pip install pywebview", file=sys.stderr)
        raise SystemExit(2)

    api = Api()
    if args.session:
        try:
            data = load_session_file(args.session)
        except (OSError, ValueError) as e:
            print(f"No se pudo leer la sesión: {e}", file=sys.stderr)
            raise SystemExit(2)
        tool_dir = None
        for b in data.get("batches", []):
            td = (b.get("internal_ref") or {}).get("tool_dir")
            if td and os.path.isdir(td):
                tool_dir = td
                break
        if tool_dir and not os.environ.get("MKVTOOLNIX_PATH"):
            os.environ["MKVTOOLNIX_PATH"] = tool_dir
        api.load_batches(data.get("batches", []), result_path=args.result)
    else:
        api._result_path = args.result
    try:
        n, mb = cleanup_cache()
        if n:
            print(f"[cache] {n} extracciones caducadas borradas ({mb:.1f} MB)")
    except Exception as e:
        print(f"[cache] limpieza omitida: {e}")
    index = os.path.join(WEB_DIR, "index.html")
    window = webview.create_window(
        "Comparador de subtítulos en batch",
        url=index,
        js_api=api,
        width=1380,
        height=880,
        min_size=(1024, 640),
    )
    api._window = window
    webview.start(debug=False)


if __name__ == "__main__":
    main()
