from PySide6.QtWidgets import QPushButton

from packages.Startup.I18n import tr
from packages.Tabs.SubtitleTab.Widgets.Compare.launcher import CompareLauncher
from packages.Widgets.WarningDialog import WarningDialog


class FreeCompareButton(QPushButton):
    """Open the read-only free comparison window (loaded sources only)."""

    def __init__(self, tab_index: int, parent=None):
        super().__init__(tr("Free comparison…"), parent)
        self.tab_index = tab_index
        self.setToolTip(
            tr(
                "Compare embedded tracks and loaded external batches freely.\n"
                "Read-only: does not prepare substitutions or lock the tab."
            )
        )
        self._launcher = CompareLauncher(self)
        self._launcher.failed_signal.connect(self._on_failed)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        self._launcher.launch_free(tab_index=self.tab_index)

    def _on_failed(self, message: str) -> None:
        dialog = WarningDialog(
            window_title=tr("Free comparison"),
            info_message=message,
            parent=self.window(),
        )
        dialog.execute_wth_no_block()
