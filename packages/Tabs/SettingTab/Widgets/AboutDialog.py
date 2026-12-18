from PySide6 import QtCore, QtGui
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from packages.Startup.GlobalFiles import (
    MKVMERGE_VERSION,
    MKVPROPEDIT_VERSION,
    AppIconPath,
    Use_System_PG,
)
from packages.Startup.GlobalIcons import AboutIcon
from packages.Startup.I18n import tr
from packages.Startup.Options import Options, save_options
from packages.Startup.PreDefined import GitHubIssuesUrlTag, GitHubRepoUrlTag, GPLV2UrlTag
from packages.Startup.Updater import (
    CombinedResult,
    CombinedUpdateCheck,
    get_current_version,
    parse_mkvmerge_version,
    should_notify,
    today_iso,
)
from packages.Startup.Version import RELEASE_SUFFIX, VERSION
from packages.Tabs.SettingTab.Widgets.UpdateAvailableDialog import (
    UpdateAvailableDialog,
    build_update_items,
)
from packages.Widgets.MyDialog import MyDialog
from packages.Widgets.WarningDialog import WarningDialog


class AboutDialog(MyDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("About MKV Muxing Batch GUI"))
        self.setWindowIcon(AboutIcon)
        self.app_icon_label = QLabel()
        self.app_icon_label.setPixmap(QPixmap(AppIconPath).scaledToHeight(175))
        self.app_name_label = QLabel(tr("MKV Muxing Batch GUI"))
        self.app_current_version = QLabel(
            tr("Version: ") + str(VERSION) + str(RELEASE_SUFFIX)
        )
        self.app_mkvmerge_current_version = QLabel(str(MKVMERGE_VERSION))
        self.app_mkvpropedit_current_version = QLabel(str(MKVPROPEDIT_VERSION))
        self.app_link_github_label = QLabel(
            tr("Check for updates on: ") + GitHubRepoUrlTag
        )
        self.app_link_github_label.setOpenExternalLinks(True)
        self.app_licence_label = QLabel(
            tr("MKV Muxing Batch GUI is released under the ")
            + GPLV2UrlTag
            + tr("+ licence")
        )
        self.app_licence_label.setOpenExternalLinks(True)
        self.app_warranty_label = QLabel()
        self.app_warranty_label.setText(
            tr(
                "it is provided as is with no warranty of any kind, including the \n"
                "warranty of design and fitness for a particular purpose"
            )
        )
        self.app_warranty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.app_bug_report_label = QLabel(
            tr("You can report issues on the ") + GitHubIssuesUrlTag
        )
        self.app_bug_report_label.setOpenExternalLinks(True)
        self.app_bug_report_issue_link_label = QLabel(
            tr("please visit the ") + GitHubIssuesUrlTag
        )
        self.app_bug_report_issue_link_label.setOpenExternalLinks(True)
        # self.app_follow_me_label = QLabel("Contact me on:")
        self.app_bug_report_label.setOpenExternalLinks(True)
        # self.social_twitter_label = TwitterLabel()
        # self.social_telegram_label = TelegramLabel()
        self.ok_button = QPushButton(tr("OK"))
        self.check_updates_button = QPushButton(tr("Check for updates"))
        self.check_updates_button.setToolTip(tr("Check fork releases now via GitHub API"))
        self.update_status_label = QLabel("")
        self.update_tools_status_label = QLabel("")
        self.update_tools_status_label.setToolTip(
            tr(
                "Version from the official latest-release.xml feed, "
                "which may lag behind the downloads page"
            )
        )
        self.update_checker = CombinedUpdateCheck(parent=self)
        self.update_checker.done.connect(self.on_updates_done)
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
        self.main_layout.addWidget(
            self.update_tools_status_label, alignment=Qt.AlignmentFlag.AlignCenter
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
        self.update_checker.cancel()
        self.close()

    def tools_title(self) -> str:
        if Use_System_PG:
            return tr("MKVToolNix (system)")
        return tr("MKVToolNix (portable)")

    def check_updates_now(self):
        include_tools = Options.Update_Check_Tools_Enabled
        tool_version = parse_mkvmerge_version(MKVMERGE_VERSION)
        if include_tools and not tool_version:
            include_tools = False
            self.update_tools_status_label.setText(tr("Tools check unavailable"))
        self.check_updates_button.setEnabled(False)
        self.update_status_label.setText(tr("Checking..."))
        if include_tools:
            self.update_tools_status_label.setText(tr("Checking..."))
        elif tool_version:
            self.update_tools_status_label.setText("")
        if not self.update_checker.start(
            include_tools=include_tools, tool_version=tool_version
        ):
            self.check_updates_button.setEnabled(True)
            self.update_status_label.setText("")
            if tool_version:
                self.update_tools_status_label.setText("")
            return

    def on_updates_done(self, result: CombinedResult):
        self.check_updates_button.setEnabled(True)
        current = get_current_version()
        if result.app_error:
            self.update_status_label.setText(tr("Check failed"))
        elif result.app_release and should_notify(
            result.app_release.tag_name, current, Options.Update_Skipped_Version
        ):
            self.update_status_label.setText(
                tr(
                    "New version available: {version}",
                    version=result.app_release.tag_name,
                )
            )
        elif result.app_release:
            self.update_status_label.setText(
                tr("You are up to date ({current})", current=current)
            )
        else:
            self.update_status_label.setText(tr("Check failed"))
        needs_save = False
        if result.tools_info is not None:
            today = today_iso()
            if Options.Update_Tools_Last_Check != today:
                Options.Update_Tools_Last_Check = today
                needs_save = True
            self.update_tools_status_label.setText(
                tr(
                    "MKVToolNix v{running} (latest v{available})",
                    running=result.tools_info.running,
                    available=result.tools_info.available,
                )
            )
        elif result.tools_error:
            self.update_tools_status_label.setText(tr("Tools check failed"))
        failures = [
            message for message in (result.app_error, result.tools_error) if message
        ]
        items = build_update_items(
            app_release=result.app_release,
            app_skipped=Options.Update_Skipped_Version,
            tools_info=result.tools_info,
            tools_skipped=Options.Update_Tools_Skipped_Version,
            tools_title=self.tools_title(),
            current_version=current,
        )
        if failures and not items:
            warning_dialog = WarningDialog(
                window_title=tr("Update check failed"),
                info_message=tr("Could not check for updates:\n") + "\n".join(failures),
                parent=self,
            )
            warning_dialog.execute()
        if not items:
            return
        update_dialog = UpdateAvailableDialog(items, parent=self)
        skipped_keys = update_dialog.execute()
        if "app" in skipped_keys and result.app_release is not None:
            Options.Update_Skipped_Version = result.app_release.tag_name
            needs_save = True
        if "tools" in skipped_keys and result.tools_info is not None:
            Options.Update_Tools_Skipped_Version = result.tools_info.available
            needs_save = True
        if needs_save:
            save_options()

    def disable_question_mark_window(self):
        self.setWindowFlag(QtCore.Qt.WindowType.WindowContextHelpButtonHint, on=False)

    def showEvent(self, a0: QtGui.QShowEvent) -> None:
        super().showEvent(a0)
        self.setFixedSize(QSize(self.size().width() + 30, self.size().height()))

    def execute(self):
        self.exec()
