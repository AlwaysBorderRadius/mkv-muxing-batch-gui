"""Lectura de pistas y extraccion desde .mkv usando MKVToolNix (mkvmerge/mkvextract)."""
import json
import os
import re
import shutil
import subprocess
import threading

CANDIDATE_DIRS = [
    r"C:\Program Files\MKVToolNix",
]

_STARTUPINFO = None
if os.name == "nt":
    try:
        _STARTUPINFO = subprocess.STARTUPINFO()
        _STARTUPINFO.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    except Exception:
        _STARTUPINFO = None


def find_exe(name):
    """Busca mkvmerge/mkvextract en env, rutas conocidas y PATH."""
    # Launcher inyecta MKVTOOLNIX_PATH desde GlobalFiles (stdlib only).
    env_dir = os.environ.get("MKVTOOLNIX_PATH", "")
    if env_dir and os.path.isdir(env_dir):
        cand = os.path.join(env_dir, name)
        if os.path.isfile(cand):
            return cand
    for d in CANDIDATE_DIRS:
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    w = shutil.which(name.replace(".exe", ""))
    if w:
        return w
    w = shutil.which(name)
    if w:
        return w
    return None


def _run(exe, args, timeout=60):
    cre = {"startupinfo": _STARTUPINFO} if _STARTUPINFO else {}
    try:
        return subprocess.run(
            [exe] + args, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, **cre)
    except subprocess.TimeoutExpired:
        raise TimeoutError(
            f"tiempo agotado tras {timeout}s (archivo muy grande o disco lento)")


def list_sub_tracks(mkv_path):
    """Devuelve (tracks_sub, error). Cada track: id, number, language, name, codec, codec_id, default, forced, is_text."""
    exe = find_exe("mkvmerge.exe")
    if not exe:
        return None, "No se encontro mkvmerge.exe (instala MKVToolNix)"
    try:
        # -J recorre el archivo entero; en discos lentos puede tardar minutos
        r = _run(exe, ["-J", mkv_path], timeout=300)
    except Exception as e:
        return None, f"Error ejecutando mkvmerge: {e}"
    if r.returncode != 0:
        return None, (r.stderr or r.stdout or "mkvmerge fallo")[:500]
    try:
        data = json.loads(r.stdout)
    except Exception as e:
        return None, f"No se pudo leer la info del mkv: {e}"
    subs = []
    for t in data.get("tracks", []):
        if t.get("type") != "subtitles":
            continue
        p = t.get("properties", {})
        subs.append({
            "id": t.get("id"),
            "number": p.get("number"),
            "language": p.get("language") or "?",
            "language_ietf": p.get("language_ietf") or "",
            "name": p.get("track_name") or "",
            "codec": t.get("codec") or "",
            "codec_id": p.get("codec_id") or "",
            "default": bool(p.get("default_track")),
            "forced": bool(p.get("forced_track")),
            "is_text": bool(p.get("text_subtitles")),
        })
    return subs, None


def track_label(t):
    flags = []
    if t.get("default"):
        flags.append("predet.")
    if t.get("forced"):
        flags.append("forzada")
    flag = (" [" + ",".join(flags) + "]") if flags else ""
    return (f'TID {t["id"]} (nº{t.get("number")}) [{t.get("language")}] '
            f'{t.get("codec")} "{t.get("name")}"{flag}')


def resolve_tid(mkv_path, chosen):
    """Aplica la pista elegida una vez a otro mkv.
    Devuelve (tid, advertencia|None, error|None, track|None)."""
    subs, err = list_sub_tracks(mkv_path)
    if err:
        return None, None, err, None
    if not subs:
        return None, None, "El mkv no tiene pistas de subtitulos", None
    want_tid = chosen.get("id")
    for t in subs:
        if t["id"] == want_tid:
            if not t["is_text"]:
                return None, None, f'La pista TID {want_tid} es de imagen (PGS/VobSub), no comparable como texto', None
            warn = None
            if (t.get("language") != chosen.get("language")
                    or t.get("name") != chosen.get("name")):
                warn = (f'TID {want_tid} existe pero es [{t.get("language")}] "{t.get("name")}" '
                        f'(se esperaba [{chosen.get("language")}] "{chosen.get("name")}")')
            return want_tid, warn, None, t
    # fallback: mismo idioma + nombre
    for t in subs:
        if (t.get("language") == chosen.get("language")
                and t.get("name") == chosen.get("name") and t["is_text"]):
            return t["id"], f'No existe TID {want_tid}; se uso TID {t["id"]} por coincidencia idioma+nombre', None, t
    for t in subs:
        if t.get("language") == chosen.get("language") and t["is_text"]:
            return t["id"], f'No existe TID {want_tid}; se uso TID {t["id"]} (mismo idioma)', None, t
    return None, None, (f'No se encontro pista equivalente a TID {want_tid} '
                        f'[{chosen.get("language")}] "{chosen.get("name")}"'), None


def extract_track(mkv_path, tid, dest_path):
    return extract_track_progress(mkv_path, tid, dest_path)


def extract_track_progress(mkv_path, tid, dest_path, on_pct=None, timeout=600):
    """Extrae una pista con progreso en streaming.

    on_pct(pct:int) se llama con 0..100 segun lo que imprime mkvextract
    ("Progreso: NN%"). timeout en segundos (archivos grandes en frio
    pueden tardar minutos la primera vez).
    """
    exe = find_exe("mkvextract.exe")
    if not exe:
        # fallback: buscar junto a mkvmerge
        m = find_exe("mkvmerge.exe")
        if m:
            cand = os.path.join(os.path.dirname(m), "mkvextract.exe")
            if os.path.isfile(cand):
                exe = cand
    if not exe or not os.path.isfile(exe):
        return "No se encontro mkvextract.exe (MKV Muxing Batch GUI solo trae mkvmerge; usa C:\\Program Files\\MKVToolNix)"
    cre = {"startupinfo": _STARTUPINFO} if _STARTUPINFO else {}
    try:
        proc = subprocess.Popen(
            [exe, "tracks", mkv_path, f"{tid}:{dest_path}"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1, **cre)
    except Exception as e:
        return f"Error ejecutando mkvextract: {e}"

    pct_re = re.compile(r"(\d{1,3})\s*%")
    state = {"last": -1}

    def drain():
        try:
            # mkvextract emite "Progreso: NN%" con \r y sin \n: leer de 1 en 1,
            # porque read(n) en modo texto bloquearia hasta juntar n caracteres
            # y el % llegaria de golpe al final.
            buf = ""
            while True:
                ch = proc.stdout.read(1)
                if not ch:
                    break
                buf += ch
                if ch in "\r\n" or len(buf) >= 4096:
                    for m in pct_re.finditer(buf):
                        try:
                            p = max(0, min(100, int(m.group(1))))
                        except ValueError:
                            continue
                        if p != state["last"]:
                            state["last"] = p
                            try:
                                on_pct(p)
                            except Exception:
                                pass
                    # conservar la cola por si un numero quedo partido
                    buf = buf[-8:]
        except Exception:
            pass

    t = threading.Thread(target=drain, daemon=True)
    t.start()
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
            proc.wait(timeout=10)
        except Exception:
            pass
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass
        t.join(timeout=10)
        return (f"mkvextract tardo mas de {timeout}s y se aborto "
                f"(archivo muy grande o disco lento; reintenta)")
    t.join(timeout=15)
    if rc != 0:
        return "mkvextract fallo (codigo %d)" % rc
    if not os.path.isfile(dest_path) or os.path.getsize(dest_path) == 0:
        return "mkvextract no genero ningun archivo (pista vacia?)"
    return None
