"""Append the corrected subtitle as an 'ES-ES Fixed' track with mkvmerge."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from mkv_tools import find_exe

_log = logging.getLogger(__name__)

DEFAULT_TRACK_NAME = "ES-ES Fixed"
DEFAULT_LANGUAGE = "spa"
PKG_TEMPLATE = " [ES-ES Fixed].mkv"


def _startupinfo():
    if os.name == "nt":
        try:
            info = subprocess.STARTUPINFO()
            info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            return info
        except Exception:  # noqa: BLE001 - best-effort hidden console window
            return None
    return None


def default_output_path(video_path: str, out_dir: str | None = None) -> Path:
    video = Path(video_path)
    target_dir = Path(out_dir) if out_dir else video.parent
    return target_dir / f"{video.stem}{PKG_TEMPLATE}"


def mux_corrected_track(
    video_path: str,
    subtitle_path: str,
    out_mkv: str,
    *,
    track_name: str = DEFAULT_TRACK_NAME,
    language: str = DEFAULT_LANGUAGE,
    on_progress=None,
    cancel=None,
    timeout: float = 7200.0,
) -> tuple[str | None, str | None]:
    """Mux video_path + subtitle_path into out_mkv.

    Returns (out_path, None) or (None, error_message).
    """
    exe = find_exe("mkvmerge.exe")
    if not exe:
        return None, "mkvmerge.exe not found (install MKVToolNix)"
    if not os.path.isfile(video_path):
        return None, f"Video not found: {video_path}"
    if not os.path.isfile(subtitle_path):
        return None, f"Corrected subtitle not found: {subtitle_path}"
    out_path = os.path.abspath(out_mkv)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    subtitle_abs = os.path.abspath(subtitle_path)
    args = [
        "-o",
        out_path,
        "--gui-mode",
        os.path.abspath(video_path),
        "--language",
        f"0:{language}",
        "--track-name",
        f"0:{track_name}",
        "--default-track-flag",
        "0:no",
        "--forced-display-flag",
        "0:no",
    ]
    if subtitle_abs.lower().endswith(".srt"):
        args.extend(["--sub-charset", "0:UTF-8"])
    args.append(subtitle_abs)
    startupinfo = _startupinfo()
    creation = {"startupinfo": startupinfo} if startupinfo else {}
    pct_re = re.compile(r"#GUI#progress\s+(\d{1,3})%")
    state = {"last": -1, "pct": 0, "tail": []}

    def emit(pct: int) -> None:
        pct = max(0, min(100, int(pct)))
        state["pct"] = pct
        if pct != state["last"]:
            state["last"] = pct
            if on_progress:
                try:
                    on_progress(pct)
                except Exception:  # noqa: BLE001 - observer must not break mux
                    _log.warning("cr-subfix mux progress callback failed", exc_info=True)

    try:
        proc = subprocess.Popen(
            [exe, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **creation,
        )
    except OSError as exc:
        return None, f"Could not start mkvmerge: {exc}"

    def drain() -> None:
        try:
            if proc.stdout is None:
                return
            for line in proc.stdout:
                match = pct_re.search(line)
                if match:
                    emit(int(match.group(1)))
                elif line.strip():
                    state["tail"].append(line.strip())
                    if len(state["tail"]) > 40:
                        state["tail"].pop(0)
        except Exception:  # noqa: BLE001 - output reader ends with process
            _log.warning("mkvmerge output reader stopped", exc_info=True)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    deadline = time.time() + float(timeout)
    cancelled = False

    def stop_process() -> None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001 - escalate to kill
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001 - report kill failure
                _log.warning("Could not stop mkvmerge process", exc_info=True)

    def remove_output(reason: str) -> None:
        try:
            if os.path.isfile(out_path):
                os.remove(out_path)
        except OSError:
            _log.warning("Could not remove %s output %s", reason, out_path, exc_info=True)

    while True:
        if proc.poll() is not None:
            break
        if cancel and cancel():
            cancelled = True
            stop_process()
            break
        if time.time() > deadline:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001 - report timeout kill failure
                _log.warning("Could not kill timed-out mkvmerge", exc_info=True)
            reader.join(timeout=5)
            remove_output("timed-out")
            return None, f"mkvmerge timed out after {int(timeout)}s"
        time.sleep(0.15)
    try:
        rc = proc.wait(timeout=10)
    except Exception:  # noqa: BLE001 - fallback rc
        rc = proc.poll()
    reader.join(timeout=10)
    if cancelled:
        remove_output("cancelled")
        return None, "cancelled"
    if rc != 0:
        detail = "\n".join(state["tail"][-6:]) or f"mkvmerge exit code {rc}"
        remove_output("failed")
        return None, f"mkvmerge failed (code {rc}): {detail}"
    if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        return None, "mkvmerge finished without creating the output file"
    emit(100)
    return out_path, None
