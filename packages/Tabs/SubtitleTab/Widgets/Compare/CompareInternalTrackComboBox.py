from PySide6.QtWidgets import QComboBox

from packages.Startup.InitializeScreenResolution import screen_size
from packages.Tabs.GlobalSetting import GlobalSetting


def _track_label(track_id: str, language: str, name: str) -> str:
    label = f"TID {track_id} [{language}]"
    if name and name != "[Old]":
        label += f' "{name}"'
    return label


class CompareInternalTrackComboBox(QComboBox):
    """Pista interna de referencia para comparar este batch.

    Guarda TID en GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID[tab].
    None = este batch no viaja al comparador.
    """

    def __init__(self, tab_index: int):
        super().__init__()
        self.tab_index = tab_index
        self.setMinimumWidth(screen_size.width() // 10)
        self.setMaxVisibleItems(12)
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")
        self.setToolTip(
            "Internal subtitle track used as reference (A).\n"
            "None = this batch is skipped by the compare window."
        )
        self.refresh_tracks()
        self.currentIndexChanged.connect(self._on_index_changed)

    def refresh_tracks(self) -> None:
        current = GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID.get(self.tab_index)
        self.blockSignals(True)
        try:
            self.clear()
            self.addItem("Sin comparar", userData=None)
            for tid, label in self._collect_tracks():
                self.addItem(label, userData=tid)
            if current is None:
                self.setCurrentIndex(0)
            else:
                idx = self.findData(str(current))
                self.setCurrentIndex(max(idx, 0))
            self._update_tooltip()
        finally:
            self.blockSignals(False)

    @staticmethod
    def _collect_tracks() -> list[tuple[str, str]]:
        """Union of internal subtitle tracks across loaded videos.

        Same TID with differing language/name across episodes is
        labelled [varies] so the combo never pretends uniformity.
        """
        infos = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_INFO
        by_id: dict[str, set[tuple[str, str]]] = {}
        for tracks in infos or []:
            for track in tracks or []:
                tid = str(track.id)
                by_id.setdefault(tid, set()).add(
                    (str(track.language or ""), str(track.track_name or ""))
                )
        out: list[tuple[str, str]] = []
        for tid in sorted(by_id, key=lambda v: int(v) if v.isdigit() else v):
            variants = by_id[tid]
            if len(variants) == 1:
                lang, name = next(iter(variants))
                out.append((tid, _track_label(tid, lang, name)))
            else:
                out.append((tid, f"TID {tid} [varies by episode]"))
        return out

    def auto_detect_by_language(self) -> None:
        """Preselect TID whose language exactly matches the batch."""
        if GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID.get(self.tab_index) is not None:
            return
        wanted = (GlobalSetting.SUBTITLE_LANGUAGE.get(self.tab_index) or "").strip().lower()
        if not wanted:
            return
        for tid, _label in self._collect_tracks():
            infos = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_INFO
            tracks = infos[0] if infos else []
            for track in tracks or []:
                if str(track.id) != tid:
                    continue
                lang = str(track.language or "").strip().lower()
                code = str(getattr(track, "language_code", "") or "").strip().lower()
                if wanted in (lang, code):
                    self.set_tid(tid)
                    return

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
            self.setToolTip("Sin comparar: this batch is skipped by the compare window.")
        else:
            self.setToolTip(f"Compare against internal TID {tid} (A).")
