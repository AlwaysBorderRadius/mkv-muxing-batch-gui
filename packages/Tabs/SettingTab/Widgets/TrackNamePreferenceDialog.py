from PySide6 import QtGui
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from packages.Startup.I18n import tr
from packages.Widgets.ListWidget import ListWidget
from packages.Widgets.MyDialog import MyDialog


class TrackNamePreferenceDialog(MyDialog):
    def __init__(
        self,
        old_favorite: list[str],
        parent=None,
        title: str = "Subtitle Track Names Preference",
        label: str = "Favorite Subtitle Track Names:",
    ):
        super().__init__(parent)
        self.old_favorite = old_favorite
        self.current_favorite = self.old_favorite.copy()
        self.setWindowTitle(tr(title))
        self.track_names_label = QLabel(tr(label))
        self.track_names_list = ListWidget()
        self.track_names_list.addItems(self.old_favorite)
        self.track_names_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.new_track_name_label = QLabel(tr("New name:"))
        self.new_track_name_lineEdit = QLineEdit()
        self.new_track_name_lineEdit.setClearButtonEnabled(True)
        self.add_name_button = QPushButton(tr("Add"))
        self.remove_names_button = QPushButton(tr("Remove Selected"))
        self.move_up_button = QPushButton(tr("Move Up"))
        self.move_down_button = QPushButton(tr("Move Down"))
        self.edit_name_button = QPushButton(tr("Edit Selected"))
        self.ok_button = QPushButton(tr("OK"))
        self.cancel_button = QPushButton(tr("Cancel"))
        self.selected_items_from_track_names = []
        self.editing_row: int | None = None
        self.add_name_layout = QHBoxLayout()
        self.list_buttons_layout = QHBoxLayout()
        self.dialog_buttons_layout = QHBoxLayout()
        self.main_layout = QVBoxLayout()
        self.setup_add_name_layout()
        self.setup_list_buttons_layout()
        self.setup_dialog_buttons_layout()
        self.setup_main_layout()
        self.disable_question_mark_window()
        self.signal_connect()
        self.new_track_name_lineEdit.setFocus()

    def setup_add_name_layout(self):
        self.add_name_layout.addWidget(self.new_track_name_label)
        self.add_name_layout.addWidget(self.new_track_name_lineEdit, stretch=1)
        self.add_name_layout.addWidget(self.add_name_button)

    def setup_list_buttons_layout(self):
        self.list_buttons_layout.addStretch()
        self.list_buttons_layout.addWidget(self.move_up_button)
        self.list_buttons_layout.addWidget(self.move_down_button)
        self.list_buttons_layout.addWidget(self.edit_name_button)
        self.list_buttons_layout.addWidget(self.remove_names_button)
        self.remove_names_button.setEnabled(False)
        self.move_up_button.setEnabled(False)
        self.move_down_button.setEnabled(False)
        self.edit_name_button.setEnabled(False)

    def setup_dialog_buttons_layout(self):
        self.dialog_buttons_layout.addStretch()
        self.dialog_buttons_layout.addWidget(self.ok_button)
        self.dialog_buttons_layout.addWidget(self.cancel_button)
        self.dialog_buttons_layout.addStretch()

    def setup_main_layout(self):
        self.main_layout.addWidget(self.track_names_label)
        self.main_layout.addWidget(self.track_names_list)
        self.main_layout.addLayout(self.list_buttons_layout)
        self.main_layout.addLayout(self.add_name_layout)
        self.main_layout.addLayout(self.dialog_buttons_layout)
        self.setLayout(self.main_layout)
        self.track_names_list.clearSelection()

    def signal_connect(self):
        self.ok_button.clicked.connect(self.click_yes)
        self.cancel_button.clicked.connect(self.click_no)
        self.add_name_button.clicked.connect(self.add_name_button_clicked)
        self.new_track_name_lineEdit.returnPressed.connect(self.add_name_button_clicked)
        self.remove_names_button.clicked.connect(self.remove_names_button_clicked)
        self.move_up_button.clicked.connect(self.move_up_button_clicked)
        self.move_down_button.clicked.connect(self.move_down_button_clicked)
        self.edit_name_button.clicked.connect(self.edit_name_button_clicked)
        self.track_names_list.itemDoubleClicked.connect(
            self.track_name_item_double_clicked
        )
        self.track_names_list.itemSelectionChanged.connect(
            self.update_selected_track_names_selected
        )

    def update_selected_track_names_selected(self):
        selected_items = self.track_names_list.selectedItems()
        self.selected_items_from_track_names = [item.text() for item in selected_items]
        if self.editing_row is not None:
            selected_rows = [self.track_names_list.row(item) for item in selected_items]
            if selected_rows != [self.editing_row]:
                self.cancel_edit_mode()
        self.refresh_list_buttons_state()

    def refresh_list_buttons_state(self):
        selected_items = self.track_names_list.selectedItems()
        count = self.track_names_list.count()
        self.remove_names_button.setEnabled(len(selected_items) > 0)
        single_selection = len(selected_items) == 1
        self.edit_name_button.setEnabled(single_selection)
        if not single_selection:
            self.move_up_button.setEnabled(False)
            self.move_down_button.setEnabled(False)
            return
        row = self.track_names_list.row(selected_items[0])
        self.move_up_button.setEnabled(row > 0)
        self.move_down_button.setEnabled(row < count - 1)

    def add_name_button_clicked(self):
        if self.editing_row is not None:
            self.save_edited_name()
            return
        new_name = self.new_track_name_lineEdit.text().strip()
        if new_name == "":
            return
        for i in range(self.track_names_list.count()):
            if self.track_names_list.item(i).text() == new_name:
                return
        self.track_names_list.addItem(new_name)
        self.new_track_name_lineEdit.clear()
        self.new_track_name_lineEdit.setFocus()

    def track_name_item_double_clicked(self, item):
        row = self.track_names_list.row(item)
        if row == self.editing_row:
            return
        self.start_edit_mode(row)

    def edit_name_button_clicked(self):
        selected_items = self.track_names_list.selectedItems()
        if len(selected_items) != 1:
            return
        row = self.track_names_list.row(selected_items[0])
        if row == self.editing_row:
            self.cancel_edit_mode()
            self.track_names_list.clearSelection()
            return
        self.start_edit_mode(row)

    def start_edit_mode(self, row: int):
        item = self.track_names_list.item(row)
        if item is None:
            return
        self.editing_row = row
        self.new_track_name_lineEdit.setText(item.text())
        self.new_track_name_lineEdit.setFocus()
        self.new_track_name_lineEdit.selectAll()
        self.add_name_button.setText(tr("Save"))
        self.new_track_name_label.setText(tr("Edit name:"))

    def save_edited_name(self):
        if self.editing_row is None:
            return
        item = self.track_names_list.item(self.editing_row)
        if item is None:
            self.cancel_edit_mode()
            return
        new_name = self.new_track_name_lineEdit.text().strip()
        if new_name == "":
            return
        for i in range(self.track_names_list.count()):
            if i != self.editing_row and self.track_names_list.item(i).text() == new_name:
                return
        item.setText(new_name)
        row = self.editing_row
        self.cancel_edit_mode()
        self.track_names_list.setCurrentRow(row)

    def cancel_edit_mode(self):
        self.editing_row = None
        self.new_track_name_lineEdit.clear()
        self.add_name_button.setText(tr("Add"))
        self.new_track_name_label.setText(tr("New name:"))

    def keyPressEvent(self, a0: QtGui.QKeyEvent) -> None:
        if self.editing_row is not None and a0.key() == Qt.Key.Key_Escape:
            self.cancel_edit_mode()
            self.track_names_list.clearSelection()
            return
        super().keyPressEvent(a0)

    def move_up_button_clicked(self):
        self.move_selected_row(-1)

    def move_down_button_clicked(self):
        self.move_selected_row(1)

    def move_selected_row(self, direction: int):
        selected_items = self.track_names_list.selectedItems()
        if len(selected_items) != 1:
            return
        if self.editing_row is not None:
            self.cancel_edit_mode()
        row = self.track_names_list.row(selected_items[0])
        new_row = row + direction
        if new_row < 0 or new_row >= self.track_names_list.count():
            return
        item = self.track_names_list.takeItem(row)
        self.track_names_list.insertItem(new_row, item)
        self.track_names_list.setCurrentRow(new_row)
        self.refresh_list_buttons_state()

    def remove_names_button_clicked(self):
        if self.editing_row is not None:
            self.cancel_edit_mode()
        for item in list(self.track_names_list.selectedItems()):
            self.track_names_list.takeItem(self.track_names_list.row(item))
        self.setup_new_items_after_removal()

    def setup_new_items_after_removal(self):
        self.selected_items_from_track_names = []
        self.track_names_list.clearSelection()
        self.refresh_list_buttons_state()

    def click_yes(self):
        if self.editing_row is not None:
            self.save_edited_name()
            if self.editing_row is not None:
                self.cancel_edit_mode()
        self.current_favorite = []
        for i in range(self.track_names_list.count()):
            self.current_favorite.append(self.track_names_list.item(i).text())
        self.close()

    def click_no(self):
        self.current_favorite = self.old_favorite.copy()
        self.close()

    def showEvent(self, a0: QtGui.QShowEvent) -> None:
        super().showEvent(a0)
        self.setFixedSize(QSize(self.size().width() + 30, self.size().height()))

    def disable_question_mark_window(self):
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, on=False)

    def execute(self):
        self.exec()
