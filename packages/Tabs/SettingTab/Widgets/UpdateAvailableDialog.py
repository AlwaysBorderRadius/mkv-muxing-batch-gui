import logging
import webbrowser
from dataclasses import dataclass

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
from packages.Startup.I18n import tr
from packages.Startup.Updater import (
    ReleaseInfo,
    ToolUpdateInfo,
    should_notify,
    should_tools_notify,
)
from packages.Widgets.MyDialog import MyDialog

_log = logging.getLogger(__name__)


@dataclass
class UpdateItem:
    key: str
    title: str
    current: str
    latest: str
    url: str


def build_update_items(
    app_release: ReleaseInfo | None,
    app_skipped: str,
    tools_info: ToolUpdateInfo | None,
    tools_skipped: str,
    tools_title: str,
    current_version: str,
) -> list[UpdateItem]:
    items: list[UpdateItem] = []
    if app_release and should_notify(app_release.tag_name, current_version, app_skipped):
        items.append(
            UpdateItem(
                key="app",
                title=tr("MKV Muxing Batch GUI"),
                current=current_version,
                latest=app_release.tag_name,
                url=app_release.html_url,
            )
        )
    if tools_info and should_tools_notify(tools_info, tools_skipped):
        items.append(
            UpdateItem(
                key="tools",
                title=tools_title,
                current=tools_info.running,
                latest=tools_info.available,
                url=tools_info.download_url,
            )
        )
    return items


class UpdateAvailableDialog(MyDialog):
    def __init__(self, items: list[UpdateItem], parent=None) -> None:
        super().__init__(parent)
        self.items = list(items)
        self.skipped_keys: list[str] = []
        self.setWindowTitle(tr("New version available"))
        self.setWindowIcon(GlobalIcons.AboutIcon)
        self.main_layout = QVBoxLayout()
        self.main_layout.setContentsMargins(20, 20, 20, 20)
        self.skip_boxes: dict[str, QCheckBox] = {}
        for item in self.items:
            title_label = QLabel(
                tr(
                    "{title}: v{current} → {latest}",
                    title=item.title,
                    current=item.current,
                    latest=item.latest,
                )
            )
            skip_box = QCheckBox(tr("Skip {version}", version=item.latest))
            skip_box.setToolTip(tr("Do not notify about this version again"))
            view_button = QPushButton(tr("View"))
            view_button.setToolTip(tr("Open the download page in your browser"))
            view_button.clicked.connect(
                lambda checked=False, url=item.url: self.open_url(url)
            )
            row_layout = QHBoxLayout()
            row_layout.addWidget(skip_box, stretch=1)
            row_layout.addWidget(view_button)
            self.main_layout.addWidget(title_label)
            self.main_layout.addLayout(row_layout)
            self.skip_boxes[item.key] = skip_box
        self.later_button = QPushButton(tr("Remind me later"))
        self.later_button.setDefault(True)
        self.later_button.clicked.connect(self.click_later)
        self.open_status_label = QLabel("")
        self.main_layout.addWidget(self.open_status_label)
        self.main_layout.addWidget(self.later_button)
        self.setLayout(self.main_layout)
        self.disable_question_mark_window()

    def open_url(self, url: str) -> None:
        if not url.startswith("https://"):
            _log.warning("Refusing to open non-https URL: %r", url)
            self.open_status_label.setText(tr("Could not open link (see log)"))
            return
        try:
            webbrowser.open(url)
        except Exception as e:  # noqa: BLE001 - browser launch is best effort
            _log.warning("Could not open browser: %s", e)

    def click_later(self) -> None:
        self.skipped_keys = [
            key for key, box in self.skip_boxes.items() if box.isChecked()
        ]
        self.close()

    def disable_question_mark_window(self) -> None:
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, on=False)

    def showEvent(self, a0: QtGui.QShowEvent) -> None:
        super().showEvent(a0)
        self.setFixedSize(self.size())

    def execute(self) -> list[str]:
        self.exec()
        return self.skipped_keys
