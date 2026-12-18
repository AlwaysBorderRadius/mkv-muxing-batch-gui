"""Launch the cr-subfix 4-lane window in a separate process (QProcess)."""

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

from packages.Startup.I18n import tr
from packages.Tabs.SubtitleTab.Widgets.CrSubfix.session_builder import (
    build_crsubfix_session,
    write_crsubfix_session,
)

_HERE = Path(__file__).resolve().parent
_CRSUBFIX_APP = _HERE / "crsubfix_app.py"
_CRSUBFIX_EXE_NAMES = ("cr-subfix-subs", "cr-subfix-subs.exe")


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _resolve_crsubfix() -> tuple[str, list[str]]:
    """Return (program, args-prefix). Raises FileNotFoundError if unusable."""
    if _is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        for name in _CRSUBFIX_EXE_NAMES:
            cand = exe_dir / name
            if cand.exists():
                return str(cand), []
        raise FileNotFoundError(
            tr(
                "Frozen cr-subfix tool not found next to the main executable. "
                "Run from source (python main.py) or rebuild with setup.py."
            )
        )
    if not _CRSUBFIX_APP.exists():
        raise FileNotFoundError(
            tr("crsubfix_app.py missing at {path}", path=_CRSUBFIX_APP)
        )
    return sys.executable, [str(_CRSUBFIX_APP)]


class CrSubfixLauncher(QObject):
    """One-shot launcher. Guards against parallel cr-subfix windows."""

    failed_signal = Signal(str)

    _active: "CrSubfixLauncher | None" = None

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: QProcess | None = None
        self._released = True

    def is_running(self) -> bool:
        proc = self._process
        return proc is not None and proc.state() != QProcess.ProcessState.NotRunning

    @classmethod
    def any_running(cls) -> bool:
        inst = cls._active
        return inst is not None and inst.is_running()

    def launch(self, tab_index: int | None = None) -> None:
        if self.is_running() or CrSubfixLauncher.any_running():
            self.failed_signal.emit(tr("The ES-ES fix window is already open."))
            return
        try:
            payload, error = build_crsubfix_session(tab_index)
        except (TypeError, ValueError) as exc:
            self.failed_signal.emit(str(exc))
            return
        if error or not payload:
            self.failed_signal.emit(error or tr("No sources for the ES-ES fix window."))
            return
        try:
            program, prefix = _resolve_crsubfix()
        except FileNotFoundError as exc:
            self.failed_signal.emit(str(exc))
            return
        try:
            session_path = write_crsubfix_session(payload)
        except OSError as exc:
            self.failed_signal.emit(
                tr("Could not write session file: {error}", error=exc)
            )
            return
        self._start_process(program, [*prefix, "--session", str(session_path)])

    def _start_process(self, program: str, args: list[str]) -> None:
        proc = QProcess(self)
        self._process = proc
        self._released = False
        CrSubfixLauncher._active = self
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        proc.start(program, args)
        started = proc.waitForStarted(10000)
        if not started and not self._released:
            self.failed_signal.emit(
                tr(
                    "Could not start cr-subfix window (pywebview/WebView2 missing?). "
                    "Program: {program}",
                    program=program,
                )
            )
            self._release()

    def stop(self) -> None:
        proc = self._process
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            proc.terminate()
            if not proc.waitForFinished(3000):
                proc.kill()

    def _is_current_process(self) -> bool:
        if self._released:
            return False
        sender = self.sender()
        return sender is None or sender is self._process

    def _on_finished(self, exit_code: int, status: QProcess.ExitStatus) -> None:
        if not self._is_current_process():
            return
        crashed = status == QProcess.ExitStatus.CrashExit
        if crashed or exit_code != 0:
            self.failed_signal.emit(
                tr(
                    "cr-subfix window failed (code {code}).",
                    code=exit_code,
                )
            )
        self._release()

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if not self._is_current_process():
            return
        self.failed_signal.emit(
            tr(
                "cr-subfix process error ({error}). "
                "Check pywebview/WebView2 install and the app log.",
                error=error,
            )
        )
        self._release()

    def _release(self) -> None:
        if CrSubfixLauncher._active is self:
            CrSubfixLauncher._active = None
        proc = self._process
        self._process = None
        self._released = True
        if proc is not None:
            proc.deleteLater()
