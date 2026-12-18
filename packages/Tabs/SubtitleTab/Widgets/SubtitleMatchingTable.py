from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidgetItem

from packages.Startup.I18n import tr
from packages.Startup.InitializeScreenResolution import screen_size
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SubtitleTab.Widgets.Compare.replace_store import (
    row_will_skip_external,
)
from packages.Widgets.TableFixedHeader import TableFixedHeaderWidget
from packages.Widgets.TableWidget import TableWidget


class SubtitleMatchingTable(TableFixedHeaderWidget):
    drop_folder_and_files_signal = Signal(list)

    def __init__(self, tab_index):
        super().__init__(primarytable=TableWidget(), headername=tr("Subtitle Name"))
        self.tab_index = tab_index
        self.current_files_list = []
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.verticalScrollBar().setSingleStep(1)
        self.table.setRowCount(0)
        self.table.setAcceptDrops(True)
        self.table.verticalHeader().setDefaultSectionSize(screen_size.height() // 27)
        self.table.drop_folder_and_files_signal.connect(self.drop_files)

    def drop_files(self, paths_list):
        self.drop_folder_and_files_signal.emit(paths_list)

    def clear_table(self):
        self.table.setRowCount(0)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

    def _paint_subtitle_row(self, i, files_list, videos):
        item = QTableWidgetItem(" " + files_list[i])
        item.setToolTip(files_list[i])
        video_abs = videos[i] if i < len(videos) else ""
        if row_will_skip_external(video_abs, self.tab_index):
            item.setForeground(QColor(Qt.GlobalColor.gray))
            item.setToolTip(
                files_list[i] + tr(" - omitted when muxing (not marked in Compare)")
            )
        self.table.setItem(i, 0, item)
        item = QTableWidgetItem(str(i + 1))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setVerticalHeaderItem(i, item)

    def show_files(self):
        files_list = GlobalSetting.SUBTITLE_FILES_LIST[self.tab_index]
        videos = list(GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST)
        self.table.setRowCount(len(files_list))
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        for i in range(len(files_list)):
            self._paint_subtitle_row(i, files_list, videos)
        self.current_files_list = files_list[:]  # for copy the rel elements not refrences

    def show_files_after_swapping_deleting(self):
        files_list = GlobalSetting.SUBTITLE_FILES_LIST[self.tab_index]
        videos = list(GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST)
        self.table.setRowCount(len(files_list))
        # Repaint every row (not just changed subtitle files): a video-only
        # reorder also changes which marking each row shows.
        for i in range(len(files_list)):
            self._paint_subtitle_row(i, files_list, videos)
        self.current_files_list = files_list[:]

    def clear_selection(self):
        self.table.clearSelection()

    def select_row(self, row_id):
        self.table.selectRow(row_id)
        self.table.setFocus()
