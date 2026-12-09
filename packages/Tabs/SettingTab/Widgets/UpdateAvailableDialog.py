import logging
import webbrowser

from PySide6 import QtGui
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from packages.Startup import GlobalIcons
from packages.Startup.Options import Options, save_options
from packages.Startup.Updater import UPDATE_RELEASES_PAGE_URL
from packages.Widgets.MyDialog import MyDialog

_log = logging.getLogger(__name__)


class UpdateAvailableDialog(MyDialog):
    def __init__(
        self,
        current_version: str,
        latest_tag: str,
        release_url: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.current_version = current_version
        self.latest_tag = latest_tag
        self.release_url = release_url
        self.action = "later"
        self.setWindowTitle("New version available")
        self.setWindowIcon(GlobalIcons.AboutIcon)
        self.message_label = QLabel(
            f"You have v{current_version} — {latest_tag} is available.\n"
            "See details and download on GitHub Releases."
        )
        self.skip_check_box = QCheckBox("Skip this version")
        self.skip_check_box.setToolTip("Do not notify about this version again")
        self.view_button = QPushButton("View release")
        self.view_button.setToolTip("Open the release page in your browser")
        self.later_button = QPushButton("Remind me later")
        self.view_button.setDefault(True)
        self.buttons_layout = QHBoxLayout()
        self.buttons_layout.addStretch(1)
        self.buttons_layout.addWidget(self.view_button)
        self.buttons_layout.addWidget(self.later_button)
        self.main_layout = QVBoxLayout()
        self.main_layout.addWidget(self.message_label)
        self.main_layout.addWidget(self.skip_check_box)
        self.main_layout.addLayout(self.buttons_layout)
        self.main_layout.setContentsMargins(20, 20, 20, 20)
        self.setLayout(self.main_layout)
        self.disable_question_mark_window()
        self.view_button.clicked.connect(self.click_view)
        self.later_button.clicked.connect(self.click_later)

    def click_view(self) -> None:
        if self.skip_check_box.isChecked():
            self.action = "skipped"
            self.persist_skipped()
        else:
            self.action = "viewed"
        url = self.release_url
        if not url.startswith("https://"):
            url = UPDATE_RELEASES_PAGE_URL
        try:
            webbrowser.open(url)
        except Exception as e:  # noqa: BLE001 - browser launch is best effort
            _log.warning("Could not open browser: %s", e)
        self.close()

    def click_later(self) -> None:
        if self.skip_check_box.isChecked():
            self.action = "skipped"
            self.persist_skipped()
        else:
            self.action = "later"
        self.close()

    def persist_skipped(self) -> None:
        Options.Update_Skipped_Version = self.latest_tag
        try:
            save_options()
        except Exception as e:  # noqa: BLE001 - best effort, skip kept in memory
            _log.warning("Could not save options: %s", e)

    def disable_question_mark_window(self) -> None:
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, on=False)

    def showEvent(self, a0: QtGui.QShowEvent) -> None:
        super().showEvent(a0)
        self.setFixedSize(self.size())

    def execute(self) -> str:
        self.exec()
        return self.action
