from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox

from packages.Startup.FileTitle import (
    FILE_TITLE_CUSTOM,
    FILE_TITLE_FILENAME,
    FILE_TITLE_KEEP,
    FILE_TITLE_REMOVE,
    normalize_file_title_source,
)
from packages.Startup.I18n import tr
from packages.Startup.InitializeScreenResolution import screen_size
from packages.Startup.Options import Options, save_options
from packages.Startup.SetupThems import get_dark_palette, get_light_palette
from packages.Tabs.GlobalSetting import GlobalSetting


class FileTitleSourceComboBox(QComboBox):
    source_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.addItem(tr("Keep existing"), FILE_TITLE_KEEP)
        self.addItem(tr("Custom text"), FILE_TITLE_CUSTOM)
        self.addItem(tr("Filename"), FILE_TITLE_FILENAME)
        self.addItem(tr("Remove title"), FILE_TITLE_REMOVE)
        self.setMinimumWidth(screen_size.width() // 12)
        self.setMaxVisibleItems(8)
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")
        source = normalize_file_title_source(Options.File_Title_Source)
        index = self.findData(source)
        if index < 0:
            index = 0
            source = FILE_TITLE_KEEP
        self.setCurrentIndex(index)
        GlobalSetting.MUX_SETTING_FILE_TITLE_SOURCE = source
        self.refresh_tooltip()
        self.currentIndexChanged.connect(self.current_source_changed)

    def get_source(self) -> str:
        return str(self.currentData())

    def current_source_changed(self, _index):
        source = self.get_source()
        Options.File_Title_Source = source
        GlobalSetting.MUX_SETTING_FILE_TITLE_SOURCE = source
        save_options()
        self.refresh_tooltip()
        self.source_changed.emit(source)

    def get_current_hint(self) -> str:
        source = self.get_source()
        if source == FILE_TITLE_CUSTOM:
            return tr(
                "<nobr>Set every output file's title to the custom text below "
                "(empty = keep existing)"
            )
        if source == FILE_TITLE_FILENAME:
            return tr(
                "<nobr>Set every output file's title to its filename "
                "(without extension)"
            )
        if source == FILE_TITLE_REMOVE:
            return tr("<nobr>Remove the Title tag from every output file")
        return tr("<nobr>Keep the existing File Title of each source file")

    def refresh_tooltip(self):
        hint = self.get_current_hint()
        if not self.isEnabled() and not GlobalSetting.JOB_QUEUE_EMPTY:
            hint = hint + "<br>" + GlobalSetting.DISABLE_TOOLTIP
        self.setToolTip(hint)

    def setEnabled(self, new_state: bool):
        super().setEnabled(new_state)
        self.refresh_tooltip()

    def setDisabled(self, new_state: bool):
        super().setDisabled(new_state)
        self.refresh_tooltip()

    def update_theme_mode_state(self):
        if Options.Dark_Mode:
            self.setPalette(get_dark_palette())
        else:
            self.setPalette(get_light_palette())
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")
