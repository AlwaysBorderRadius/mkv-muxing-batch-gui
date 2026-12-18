import sys
from pathlib import Path

import PySide6
from PySide6.QtCore import QMimeData, QPoint, Signal
from PySide6.QtGui import QColor, QDrag, QKeySequence, QShortcut, Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidgetItem

from packages.Startup.I18n import tr
from packages.Startup.InitializeScreenResolution import screen_size
from packages.Startup.Options import Options
from packages.Tabs.GlobalSetting import GlobalSetting, sort_names_like_windows
from packages.Widgets.TableWidget import TableWidget


class VideoTable(TableWidget):
    ROW_MIME = "application/x-video-row"
    drop_folder_and_files_signal = Signal(list)
    update_unchecked_video_signal = Signal(int)
    update_checked_video_signal = Signal(int)
    move_video_to_down_signal = Signal(int)
    move_video_to_up_signal = Signal(int)
    reorder_video_signal = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.column_ids = {
            "Name": 0,
            "Size": 1,
        }
        self.text_color = {
            "light": {"activate": "#000000", "disable": "#787878"},
            "dark": {"activate": "#FFFFFF", "disable": "#878787"},
        }
        self._drag_source_row = -1
        self._drag_dropped = False
        self.setColumnCount(2)
        self.setRowCount(0)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDropIndicatorShown(True)
        self.checking_row_updates = True
        self.move_row_up_shortcut = None
        self.move_row_down_shortcut = None
        self.disable_table_bold_column()
        self.disable_table_edit()
        self.force_select_whole_row()
        self.force_single_row_selection()
        self.make_column_expand_as_possible(column_index=0)
        self.set_row_height(new_height=screen_size.height() // 27)
        self.setup_columns()
        self.setup_shortcuts()
        self.connect_signals()

    def setup_shortcuts(self):
        self.move_row_up_shortcut = QShortcut(QKeySequence("Ctrl+Up"), self)
        self.move_row_down_shortcut = QShortcut(QKeySequence("Ctrl+Down"), self)

    def connect_signals(self):
        self.itemChanged.connect(self.update_checked_videos_state)
        self.itemClicked.connect(self.update_selected_row)
        if GlobalSetting.JOB_QUEUE_EMPTY:
            self.move_row_up_shortcut.activated.connect(self.move_row_up)
            self.move_row_down_shortcut.activated.connect(self.move_row_down)

    def _is_internal_row_drag(self, event) -> bool:
        return event.source() is self and event.mimeData().hasFormat(self.ROW_MIME)

    def _row_at_drop_position(self, event):
        if self.rowCount() == 0:
            return None
        pos = event.position().toPoint()
        index = self.indexAt(pos)
        if index.isValid():
            return index.row()
        if pos.y() < 0:
            return 0
        return self.rowCount() - 1

    def startDrag(self, supportedActions):
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            return
        source_row = self.currentRow()
        if source_row < 0 or source_row >= self.rowCount():
            return
        self._drag_source_row = source_row
        self._drag_dropped = False
        mime = QMimeData()
        mime.setData(self.ROW_MIME, str(source_row).encode("ascii"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        rect = self.visualRect(self.model().index(source_row, 0))
        pixmap = self.viewport().grab(rect) if rect.isValid() else None
        if pixmap is not None and not pixmap.isNull():
            drag.setPixmap(pixmap)
            drag.setHotSpot(QPoint(10, min(10, pixmap.height() // 2)))
        drag.exec(Qt.DropAction.MoveAction)
        if not self._drag_dropped and 0 <= source_row < self.rowCount():
            self.selectRow(source_row)
        self._drag_source_row = -1

    def dragEnterEvent(self, event):
        if self._is_internal_row_drag(event):
            if GlobalSetting.JOB_QUEUE_EMPTY and self.rowCount() > 1:
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            else:
                event.ignore()
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._is_internal_row_drag(event):
            if not GlobalSetting.JOB_QUEUE_EMPTY or self.rowCount() <= 1:
                event.ignore()
                return
            target_row = self._row_at_drop_position(event)
            if target_row is not None and target_row != self._drag_source_row:
                self.selectRow(target_row)
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        if (
            self._drag_source_row >= 0
            and not self._drag_dropped
            and self._drag_source_row < self.rowCount()
        ):
            self.selectRow(self._drag_source_row)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        if self._is_internal_row_drag(event):
            if not GlobalSetting.JOB_QUEUE_EMPTY:
                event.ignore()
                return
            source_row = self._drag_source_row
            target_row = self._row_at_drop_position(event)
            if source_row >= 0 and target_row is not None and target_row != source_row:
                self._drag_dropped = True
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
                self.reorder_video_signal.emit(source_row, target_row)
            else:
                event.ignore()
            return
        data = event.mimeData()
        urls = data.urls()
        if not urls:
            event.ignore()
            return
        paths_to_add = []
        for url in urls:
            if sys.platform == "win32":
                current_path = url.path()[1:]
            else:
                current_path = url.path()
            paths_to_add.append(current_path)

        self.drop_folder_and_files_signal.emit(sort_names_like_windows(paths_to_add))

    def disable_table_bold_column(self):
        self.horizontalHeader().setHighlightSections(False)

    def disable_table_edit(self):
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

    def force_select_whole_row(self):
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

    def make_column_expand_as_possible(self, column_index):
        header = self.horizontalHeader()
        header.setSectionResizeMode(column_index, QHeaderView.ResizeMode.Stretch)

    def force_single_row_selection(self):
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

    def setup_columns(self):
        self.set_column_name(column_index=0, name=tr("Name"))
        self.set_column_name(column_index=1, name=tr("Size"))

    def set_column_name(self, column_index, name):
        column = QTableWidgetItem(name)
        column.setTextAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.setHorizontalHeaderItem(column_index, column)

    def set_row_height(self, new_height):
        self.verticalHeader().setDefaultSectionSize(new_height)

    def resize_2nd_column(self):
        self.setColumnWidth(1, min(self.columnWidth(0) // 2, screen_size.width() // 14))

    def resizeEvent(self, event: PySide6.QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resize_2nd_column()

    def show_files_list(
        self,
        files_names_list: list[Path],
        files_names_checked_list: list[bool],
        files_size_list: list[str],
    ):
        self.setRowCount(len(files_names_list))
        self.set_row_height(new_height=screen_size.height() // 27)
        for i in range(len(files_names_list)):
            self.set_row_number(row_number=i + 1, row_index=i)
            self.set_row_file_name(
                str(files_names_list[i]), i, files_names_checked_list[i]
            )
            self.set_row_file_size(file_size=files_size_list[i], row_index=i)
            if files_names_checked_list[i]:
                self.update_row_text_color(row_index=i, status="activate")
            else:
                self.update_row_text_color(row_index=i, status="disable")
        self.show()

    def set_row_number(self, row_number: int, row_index: int):
        row_number_item = QTableWidgetItem(str(row_number))
        row_number_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setVerticalHeaderItem(row_index, row_number_item)

    def set_row_file_size(self, file_size: str, row_index: int):
        file_size_item = QTableWidgetItem(file_size)
        self.setItem(row_index, 1, file_size_item)

    def set_row_file_name(self, file_name: str, row_index: int, is_checked=True):
        file_name_item = QTableWidgetItem(" " + file_name)
        if is_checked:
            file_name_item.setCheckState(Qt.CheckState.Checked)
        else:
            file_name_item.setCheckState(Qt.CheckState.Unchecked)
        self.setItem(row_index, 0, file_name_item)

    def update_checked_videos_state(self, item: QTableWidgetItem):
        video_index = item.row()
        if self.checking_row_updates:
            self.checking_row_updates = False
            self.update_selected_row(item=item)
            if item.checkState() == Qt.CheckState.Unchecked:
                self.update_row_text_color(row_index=video_index, status="disable")
                self.update_unchecked_video_signal.emit(video_index)
            elif item.checkState() == Qt.CheckState.Checked:
                self.update_row_text_color(row_index=video_index, status="activate")
                self.update_checked_video_signal.emit(video_index)
            self.checking_row_updates = True

    def update_video_theme(self, item: QTableWidgetItem):
        video_index = item.row()
        if item.checkState() == Qt.CheckState.Unchecked:
            self.update_row_text_color(row_index=video_index, status="disable")
        elif item.checkState() == Qt.CheckState.Checked:
            self.update_row_text_color(row_index=video_index, status="activate")

    def update_theme_mode_state(self):
        for i in reversed(range(self.rowCount())):
            self.update_video_theme(self.item(i, self.column_ids["Name"]))

    def update_row_text_color(self, row_index, status):
        if Options.Dark_Mode:
            new_color = QColor(self.text_color["dark"][status])
        else:
            new_color = QColor(self.text_color["light"][status])
        self.item(row_index, self.column_ids["Name"]).setForeground(new_color)
        self.item(row_index, self.column_ids["Size"]).setForeground(new_color)

    def update_selected_row(self, item):
        row_index = item.row()
        self.selectRow(row_index)

    def disable_selection(self):
        self.setDragEnabled(False)
        for i in reversed(range(self.rowCount())):
            self.item(i, self.column_ids["Name"]).setFlags(
                self.item(i, self.column_ids["Name"]).flags()
                & (~Qt.ItemFlag.ItemIsUserCheckable)
            )

    def enable_selection(self):
        self.setDragEnabled(True)
        for i in reversed(range(self.rowCount())):
            self.item(i, self.column_ids["Name"]).setFlags(
                self.item(i, self.column_ids["Name"]).flags()
                | Qt.ItemFlag.ItemIsUserCheckable
            )

    def move_row_down(self):
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            return
        if self.rowCount() == 0:
            return
        if self.currentRow() == (self.rowCount() - 1):
            return
        self.move_video_to_down_signal.emit(self.currentRow())

    def move_row_up(self):
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            return
        if self.rowCount() == 0:
            return
        if self.currentRow() == 0:
            return
        self.move_video_to_up_signal.emit(self.currentRow())
