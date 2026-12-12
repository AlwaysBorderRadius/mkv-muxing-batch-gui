from PySide6.QtWidgets import QPushButton

from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SubtitleTab.Widgets.Compare.launcher import CompareLauncher
from packages.Widgets.WarningDialog import WarningDialog


class CompareButton(QPushButton):
    """Abre la ventana comparadora con todos los batches configurados."""

    def __init__(self, tab_index: int, parent=None):
        super().__init__("Comparar...", parent)
        self.tab_index = tab_index
        self.setToolTip(
            "Open compare window with every batch that has\n"
            "an internal track + files. Decide replacements there."
        )
        self._launcher = CompareLauncher(self)
        self._launcher.finished_ok_signal.connect(self._on_decisions)
        self._launcher.finished_empty_signal.connect(self._on_empty)
        self._launcher.failed_signal.connect(self._on_failed)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            dialog = WarningDialog(
                window_title="Compare",
                info_message="Job queue is not empty. Finish or clear it first.",
                parent=self.window(),
            )
            dialog.execute()
            return
        # Lanza con todos los batches configurados (ventana unica con pestanas).
        self._launcher.launch(only_tab=None)

    def _on_decisions(self, decisions: list) -> None:
        dialog = WarningDialog(
            window_title="Compare",
            info_message=f"Comparador devolvió {len(decisions)} sustituciones.\n"
            "Aplicación a la cola: pendiente de fase 3 (mapa por job).",
            parent=self.window(),
        )
        dialog.execute_wth_no_block()

    def _on_empty(self, message: str) -> None:
        dialog = WarningDialog(
            window_title="Compare",
            info_message=message,
            parent=self.window(),
        )
        dialog.execute_wth_no_block()

    def _on_failed(self, message: str) -> None:
        dialog = WarningDialog(
            window_title="Compare",
            info_message=message,
            parent=self.window(),
        )
        dialog.execute_wth_no_block()
