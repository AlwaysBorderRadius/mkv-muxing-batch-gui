from PySide6.QtWidgets import QComboBox

from packages.Startup.I18n import tr
from packages.Startup.InitializeScreenResolution import screen_size
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SubtitleTab.Widgets.Compare.session_builder import (
    collect_embedded_tracks,
)


class CompareInternalTrackComboBox(QComboBox):
    """Pista interna de referencia para comparar este batch.

    Session-only: TID lives in GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID[tab].
    Never auto-selected: starts at "Sin comparar", user picks per session.
    None = este batch no viaja al comparador.
    """

    def __init__(self, tab_index: int):
        super().__init__()
        self.tab_index = tab_index
        self.setMinimumWidth(screen_size.width() // 10)
        self.setMaxVisibleItems(12)
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")
        self.setToolTip(
            tr(
                "Internal subtitle track used as reference (A).\n"
                "None = this batch is skipped by the compare window."
            )
        )
        self.refresh_tracks()
        self.currentIndexChanged.connect(self._on_index_changed)

    def refresh_tracks(self) -> None:
        current = GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID.get(self.tab_index)
        self.blockSignals(True)
        try:
            self.clear()
            self.addItem(tr("Do not compare"), userData=None)
            for tid, label in self._collect_tracks():
                self.addItem(label, userData=tid)
            if current is None:
                self.setCurrentIndex(0)
            else:
                idx = self.findData(str(current))
                if idx < 0:
                    idx = 0
                    GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID[self.tab_index] = None
                    GlobalSetting.SUBTITLE_COMPARE_INTERNAL_LABEL[self.tab_index] = ""
                self.setCurrentIndex(idx)
            self._update_tooltip()
        finally:
            self.blockSignals(False)

    @staticmethod
    def _collect_tracks() -> list[tuple[str, str]]:
        """Union of internal subtitle tracks across loaded MKV videos."""
        videos = [str(v) for v in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST]
        return [
            (entry["tid"], entry["label"]) for entry in collect_embedded_tracks(videos)
        ]

    def set_tid(self, tid: str | None) -> None:
        idx = 0 if tid is None else self.findData(str(tid))
        self.setCurrentIndex(max(idx, 0))

    def _on_index_changed(self, index: int) -> None:
        tid = self.itemData(index)
        GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID[self.tab_index] = (
            None if tid is None else str(tid)
        )
        GlobalSetting.SUBTITLE_COMPARE_INTERNAL_LABEL[self.tab_index] = (
            "" if tid is None else self.itemText(index)
        )
        self._update_tooltip()

    def _update_tooltip(self) -> None:
        tid = GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID.get(self.tab_index)
        if tid is None:
            self.setToolTip(
                tr("Do not compare: this batch is skipped by the compare window.")
            )
        else:
            self.setToolTip(tr("Compare against internal TID {tid} (A).", tid=tid))
