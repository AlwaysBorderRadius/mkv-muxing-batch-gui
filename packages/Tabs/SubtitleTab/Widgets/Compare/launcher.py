"""Launch the vendored comparator in a separate process (QProcess)."""

import sys
from contextlib import suppress
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

from packages.Startup.I18n import tr
from packages.Tabs.SubtitleTab.Widgets.Compare.session_builder import (
    build_free_compare_session,
    collect_compare_batches,
    read_compare_result,
    read_compare_session_options,
    write_compare_session,
    write_free_compare_session,
)

_HERE = Path(__file__).resolve().parent
_COMPARATOR_APP = _HERE / "comparator_app.py"
# Frozen second executable built from the same script (see setup.py).
_COMPARATOR_EXE_NAMES = ("compare-subs", "compare-subs.exe")


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _resolve_comparator() -> tuple[str, list[str]]:
    """Return (program, args-prefix). Raises FileNotFoundError if unusable."""
    if _is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        for name in _COMPARATOR_EXE_NAMES:
            cand = exe_dir / name
            if cand.exists():
                return str(cand), []
        raise FileNotFoundError(
            tr(
                "Frozen compare tool not found next to the main executable. "
                "Run from source (python main.py) or rebuild with setup.py."
            )
        )
    if not _COMPARATOR_APP.exists():
        raise FileNotFoundError(
            tr("comparator_app.py missing at {path}", path=_COMPARATOR_APP)
        )
    return sys.executable, [str(_COMPARATOR_APP)]


class CompareLauncher(QObject):
    """One-shot launcher. Guards against parallel comparator processes."""

    finished_ok_signal = Signal(list, list)
    finished_empty_signal = Signal(str)
    failed_signal = Signal(str)

    _active: "CompareLauncher | None" = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process: QProcess | None = None
        self._result_path: Path | None = None
        self._session_path: Path | None = None
        self._mode = "replace"
        self._released = True
        self._proc_error: str | None = None

    def is_running(self) -> bool:
        proc = self._process
        return proc is not None and proc.state() != QProcess.ProcessState.NotRunning

    @classmethod
    def any_running(cls) -> bool:
        inst = cls._active
        return inst is not None and inst.is_running()

    def launch(self, only_tab: int | None = None) -> None:
        if self.is_running() or CompareLauncher.any_running():
            self.failed_signal.emit(tr("Comparator is already open."))
            return
        try:
            batches, warnings = collect_compare_batches(only_tab=only_tab)
        except (TypeError, ValueError) as e:
            self.failed_signal.emit(str(e))
            return
        if not batches:
            self.failed_signal.emit("\n".join(warnings))
            return
        try:
            program, prefix = _resolve_comparator()
        except FileNotFoundError as e:
            self.failed_signal.emit(str(e))
            return
        try:
            session_path, result_path = write_compare_session(batches)
        except OSError as e:
            self.failed_signal.emit(tr("Could not write session file: {error}", error=e))
            return
        self._mode = "replace"
        self._result_path = result_path
        self._session_path = session_path
        self._start_process(
            program,
            [*prefix, "--session", str(session_path), "--result", str(result_path)],
        )

    def launch_free(self, tab_index: int | None = None) -> None:
        """Open the read-only free comparison viewer (no --result)."""
        if self.is_running() or CompareLauncher.any_running():
            self.failed_signal.emit(tr("Comparator is already open."))
            return
        try:
            payload, error = build_free_compare_session(tab_index)
        except (TypeError, ValueError) as e:
            self.failed_signal.emit(str(e))
            return
        if error or not payload:
            self.failed_signal.emit(error or tr("No sources for free comparison."))
            return
        try:
            program, prefix = _resolve_comparator()
        except FileNotFoundError as e:
            self.failed_signal.emit(str(e))
            return
        try:
            session_path = write_free_compare_session(payload)
        except OSError as e:
            self.failed_signal.emit(tr("Could not write session file: {error}", error=e))
            return
        self._mode = "free"
        self._result_path = None
        self._session_path = session_path
        self._start_process(program, [*prefix, "--session", str(session_path)])

    def _start_process(self, program: str, args: list[str]) -> None:
        proc = QProcess(self)
        self._process = proc
        self._released = False
        self._proc_error = None
        CompareLauncher._active = self
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        proc.start(program, args)
        started = proc.waitForStarted(10000)
        if not started and not self._released:
            self.failed_signal.emit(
                tr(
                    "Could not start comparator (pywebview/WebView2 missing?). "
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

    def _write_back_options(self) -> None:
        """Persist viewer option defaults for the next session (best-effort)."""
        if self._session_path is None:
            return
        opts = read_compare_session_options(self._session_path)
        if not opts:
            return
        with suppress(OSError, ValueError, TypeError, AttributeError):
            from packages.Startup.Options import Options, save_options

            Options.Compare_Ignore_Format = bool(
                opts.get("fmt", Options.Compare_Ignore_Format)
            )
            Options.Compare_Ignore_Whitespace = bool(
                opts.get("ws", Options.Compare_Ignore_Whitespace)
            )
            Options.Compare_Ignore_Numbering = bool(
                opts.get("num", Options.Compare_Ignore_Numbering)
            )
            try:
                Options.Compare_Tolerance_Ms = max(
                    0, int(opts.get("tol", Options.Compare_Tolerance_Ms))
                )
            except (TypeError, ValueError):
                pass
            Options.Compare_Show_Codes = bool(
                opts.get("showCodes", Options.Compare_Show_Codes)
            )
            Options.Compare_Pair_Identical_Slots = bool(
                opts.get("pairSlots", Options.Compare_Pair_Identical_Slots)
            )
            Options.Compare_Fast_Extract = bool(
                opts.get("fast", Options.Compare_Fast_Extract)
            )
            save_options()

    def _is_current_process(self) -> bool:
        sender = self.sender()
        if self._released:
            return False
        return sender is None or sender is self._process

    def _on_finished(self, exit_code: int, status) -> None:
        if not self._is_current_process():
            return
        crashed = status == QProcess.ExitStatus.CrashExit
        self._write_back_options()
        if self._mode == "free":
            if crashed or exit_code != 0:
                self.failed_signal.emit(
                    tr(
                        "Comparator failed (code {code}): no result written",
                        code=exit_code,
                    )
                )
            self._release()
            return
        if self._result_path is None:
            self.failed_signal.emit(tr("Comparator finished with no result path."))
            self._release()
            return
        decisions, tabs, error = read_compare_result(self._result_path)
        if decisions:
            # Decisions win: result file is the source of truth even on
            # non-zero exit (e.g. window closed right after applying).
            self.finished_ok_signal.emit(decisions, tabs)
        elif not error and not crashed and exit_code == 0:
            # Result file exists but holds no decisions: the user
            # explicitly applied an empty selection -> clear the scope.
            self.finished_ok_signal.emit([], tabs)
        elif crashed or exit_code != 0:
            detail = error or self._proc_error or tr("no result written")
            self.failed_signal.emit(
                tr(
                    "Comparator failed (code {code}): {detail}",
                    code=exit_code,
                    detail=detail,
                )
            )
        else:
            self.finished_empty_signal.emit(error or tr("No changes applied."))
        self._release()

    def _on_error(self, error) -> None:
        if not self._is_current_process():
            return
        if self._mode == "replace":
            # Keep the replace path alive for finished(): result.json may
            # already hold applied decisions even if the process then crashes.
            self._proc_error = str(error)
            return
        self.failed_signal.emit(
            tr(
                "Comparator process error ({error}). "
                "Check pywebview/WebView2 install and the app log.",
                error=error,
            )
        )
        self._release()

    def _release(self) -> None:
        if CompareLauncher._active is self:
            CompareLauncher._active = None
        self._process = None
        self._released = True
        self._proc_error = None
