from PySide6 import QtGui, QtCore
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPixmap, QFont
from PySide6.QtWidgets import QLabel, QPushButton, QHBoxLayout, QVBoxLayout

from packages.Startup.GlobalFiles import (
    AppIconPath,
    MKVMERGE_VERSION,
    MKVPROPEDIT_VERSION,
)
from packages.Startup.GlobalIcons import AboutIcon
from packages.Startup.Options import Options
from packages.Startup.PreDefined import GitHubRepoUrlTag, GPLV2UrlTag, GitHubIssuesUrlTag
from packages.Startup.Updater import (
    ReleaseInfo,
    UpdateCheckController,
    get_current_version,
    should_notify,
)
from packages.Startup.Version import VERSION, RELEASE_SUFFIX
from packages.Tabs.SettingTab.Widgets.UpdateAvailableDialog import (
    UpdateAvailableDialog,
)
from packages.Widgets.MyDialog import MyDialog
from packages.Widgets.WarningDialog import WarningDialog


class AboutDialog(MyDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About MKV Muxing Batch GUI")
        self.setWindowIcon(AboutIcon)
        self.app_icon_label = QLabel()
        self.app_icon_label.setPixmap(QPixmap(AppIconPath).scaledToHeight(175))
        self.app_name_label = QLabel("MKV Muxing Batch GUI")
        self.app_current_version = QLabel(
            "Version: " + str(VERSION) + str(RELEASE_SUFFIX)
        )
        self.app_mkvmerge_current_version = QLabel(str(MKVMERGE_VERSION))
        self.app_mkvpropedit_current_version = QLabel(str(MKVPROPEDIT_VERSION))
        self.app_link_github_label = QLabel("Check for updates on: " + GitHubRepoUrlTag)
        self.app_link_github_label.setOpenExternalLinks(True)
        self.app_licence_label = QLabel(
            "MKV Muxing Batch GUI is released under the " + GPLV2UrlTag + "+ licence"
        )
        self.app_licence_label.setOpenExternalLinks(True)
        self.app_warranty_label = QLabel()
        self.app_warranty_label.setText(
            "it is provided as is with no warranty of any kind, including the \n"
            "warranty of design and fitness for a particular purpose"
        )
        self.app_warranty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.app_bug_report_label = QLabel(
            "You can report issues on the " + GitHubIssuesUrlTag
        )
        self.app_bug_report_label.setOpenExternalLinks(True)
        self.app_bug_report_issue_link_label = QLabel(
            "please visit the " + GitHubIssuesUrlTag
        )
        self.app_bug_report_issue_link_label.setOpenExternalLinks(True)
        # self.app_follow_me_label = QLabel("Contact me on:")
        self.app_bug_report_label.setOpenExternalLinks(True)
        # self.social_twitter_label = TwitterLabel()
        # self.social_telegram_label = TelegramLabel()
        self.ok_button = QPushButton("OK")
        self.check_updates_button = QPushButton("Check for updates")
        self.check_updates_button.setToolTip(
            "Check fork releases now via GitHub API"
        )
        self.update_status_label = QLabel("")
        self.update_check = UpdateCheckController(parent=self)
        self.update_check.finished.connect(self.on_update_check_finished)
        self.update_check.failed.connect(self.on_update_check_failed)
        self.buttons_layout = QHBoxLayout()
        self.buttons_layout.addStretch(0)
        self.buttons_layout.addWidget(self.check_updates_button)
        self.buttons_layout.addWidget(self.ok_button)
        self.buttons_layout.addStretch(0)
        # self.social_media_layout = QHBoxLayout()
        # self.social_media_layout.addStretch(stretch=3)
        # self.social_media_layout.addWidget(self.social_twitter_label, stretch=0)
        # self.social_media_layout.addStretch(stretch=0)
        # self.social_media_layout.addWidget(self.social_telegram_label, stretch=0)
        # self.social_media_layout.addStretch(stretch=3)

        self.main_layout = QVBoxLayout()
        self.main_layout.addWidget(
            self.app_icon_label, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.main_layout.addWidget(
            self.app_name_label, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.main_layout.addWidget(
            self.app_current_version, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.main_layout.addWidget(
            self.app_mkvmerge_current_version, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.main_layout.addWidget(
            self.app_mkvpropedit_current_version, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.main_layout.addWidget(
            self.app_link_github_label, alignment=Qt.AlignmentFlag.AlignCenter
        )
        # self.main_layout.addWidget(self.app_licence_label, alignment=Qt.AlignmentFlag.AlignCenter)
        # self.main_layout.addWidget(self.app_warranty_label, alignment=Qt.AlignmentFlag.AlignCenter)
        self.main_layout.addWidget(
            self.app_bug_report_label, alignment=Qt.AlignmentFlag.AlignCenter
        )
        # self.main_layout.addWidget(self.app_bug_report_issue_link_label, alignment=Qt.AlignmentFlag.AlignCenter)
        # self.main_layout.addWidget(self.app_follow_me_label, alignment=Qt.AlignmentFlag.AlignCenter)
        # self.main_layout.addLayout(self.social_media_layout)
        self.main_layout.addWidget(
            self.update_status_label, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.main_layout.addLayout(self.buttons_layout)
        # self.main_layout.setContentsMargins(20, 20, 20, 20)
        self.setLayout(self.main_layout)
        self.setup_ui()
        self.signal_connect()

    def setup_app_name_label(self):
        app_name_font = self.app_name_label.font()
        app_name_font.setWeight(QFont.DemiBold)
        app_name_font.setPixelSize(self.app_name_label.fontInfo().pixelSize() + 2)
        self.app_name_label.setFont(app_name_font)

    def setup_ui(self):
        self.setup_app_name_label()
        self.disable_question_mark_window()

    def signal_connect(self):
        self.ok_button.clicked.connect(self.click_yes)
        self.check_updates_button.clicked.connect(self.check_updates_now)

    def click_yes(self):
        self.update_check.cancel()
        self.close()

    def check_updates_now(self):
        if not self.update_check.start():
            return
        self.check_updates_button.setEnabled(False)
        self.update_status_label.setText("Checking...")

    def on_update_check_finished(self, release: ReleaseInfo):
        self.check_updates_button.setEnabled(True)
        current = get_current_version()
        if should_notify(release.tag_name, current, Options.Update_Skipped_Version):
            self.update_status_label.setText(
                f"New version available: {release.tag_name}"
            )
            update_dialog = UpdateAvailableDialog(
                current_version=current,
                latest_tag=release.tag_name,
                release_url=release.html_url,
                parent=self,
            )
            update_dialog.execute()
        else:
            self.update_status_label.setText(f"You are up to date ({current})")

    def on_update_check_failed(self, message: str):
        self.check_updates_button.setEnabled(True)
        self.update_status_label.setText("Check failed")
        warning_dialog = WarningDialog(
            window_title="Update check failed",
            info_message=f"Could not check for updates:\n{message}",
            parent=self,
        )
        warning_dialog.execute()

    def disable_question_mark_window(self):
        self.setWindowFlag(QtCore.Qt.WindowType.WindowContextHelpButtonHint, on=False)

    def showEvent(self, a0: QtGui.QShowEvent) -> None:
        super().showEvent(a0)
        self.setFixedSize(QSize(self.size().width() + 30, self.size().height()))

    def execute(self):
        self.exec()
