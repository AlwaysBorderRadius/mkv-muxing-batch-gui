from PySide6.QtWidgets import QPushButton, QWidget

from packages.Startup.I18n import tr
from packages.Tabs.SubtitleTab.Widgets.CrSubfix.launcher import CrSubfixLauncher
from packages.Widgets.WarningDialog import WarningDialog


class CrSubfixButton(QPushButton):
    """Open the read-only 4-lane ES-ES review window (embedded tracks only)."""

    def __init__(self, tab_index: int, parent: QWidget | None = None) -> None:
        super().__init__(tr("Fix ES-ES…"), parent)
        self.tab_index = tab_index
        self.setToolTip(
            tr(
                "Open the 4-lane review window (EN / LATAM / ES / Result)\n"
                "using embedded subtitle tracks from the loaded MKV videos.\n"
                "Read-only: it does not modify files or lock the tab."
            )
        )
        self._launcher = CrSubfixLauncher(self)
        self._launcher.failed_signal.connect(self._on_failed)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        self._launcher.launch(tab_index=self.tab_index)

    def _on_failed(self, message: str) -> None:
        dialog = WarningDialog(
            window_title=tr("Fix ES-ES"),
            info_message=message,
            parent=self.window(),
        )
        dialog.execute_wth_no_block()
