from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent, Qt
from PySide6.QtWidgets import QApplication, QFrame, QVBoxLayout

from packages.Startup import GlobalIcons
from packages.Startup.InitializeScreenResolution import height_factor, width_factor
from packages.Startup.Options import Options, get_names_list_of_presets, save_options
from packages.Startup.Updater import (
    ReleaseInfo,
    UpdateCheckController,
    get_current_version,
    should_notify,
)
from packages.Startup.Version import RELEASE_SUFFIX, VERSION
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SettingTab.Widgets.UpdateAvailableDialog import (
    UpdateAvailableDialog,
)
from packages.Tabs.TabsManager import TabsManager
from packages.Widgets.ChoosePresetDialog import ChoosePresetDialog
from packages.Widgets.CloseDialogWhileAtLeastOneOptionSelected import (
    CloseDialogWhileAtLeastOneOptionSelected,
)
from packages.Widgets.CloseDialogWhileMuxingOn import CloseDialogWhileMuxingOn
from packages.Widgets.MyMainWindow import MyMainWindow
from packages.Widgets.TaskBarProgress import TaskBarProgress


def check_if_exit_when_muxing_on():
    close_dialog = CloseDialogWhileMuxingOn()
    close_dialog.execute()
    if close_dialog.result == "Exit":
        return True
    else:
        return False


def check_if_exit_while_selected_one_option():
    close_dialog = CloseDialogWhileAtLeastOneOptionSelected()
    close_dialog.execute()
    if close_dialog.result == "Exit":
        return True
    else:
        return False


class MainWindow(MyMainWindow):

    def __init__(self, args, parent=None):
        super().__init__(args=args, parent=parent)
        self.apply_saved_window_placement(
            int(width_factor * 1160), int(height_factor * 635)
        )
        self.setWindowTitle("MKV Muxing Batch GUI v" + str(VERSION) + str(RELEASE_SUFFIX))
        self.setWindowIcon(GlobalIcons.AppIcon)
        self.tabs = TabsManager()
        self.tabs_frame = QFrame()
        self.tabs_layout = QVBoxLayout()
        self.setup_tabs_layout()
        self.setCentralWidget(self.tabs_frame)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.update_theme()
        Options.CurrentPreset = Options.DefaultPresets[Options.FavoritePresetId]
        self.show_window()
        self.update_theme()
        self.check_if_need_to_show_choose_preset_dialog(parent=self.window())
        self.tabs.set_preset_options()
        self.task_bar_progress = TaskBarProgress(window_id=self.winId())
        self.connect_signals()
        self.update_theme()
        self.update_check = UpdateCheckController(parent=self)
        self.update_check.finished.connect(self.on_update_check_finished)
        self.update_deferred = False
        self.schedule_update_check()

    def connect_signals(self):
        self.tabs.currentChanged.connect(self.update_minimum_size)
        self.tabs.task_bar_start_muxing_signal.connect(
            self.task_bar_progress.start_muxing
        )
        self.tabs.update_task_bar_progress_signal.connect(
            self.task_bar_progress.update_progress
        )
        self.tabs.update_task_bar_paused_signal.connect(
            self.task_bar_progress.pause_progress
        )
        self.tabs.update_task_bar_clear_signal.connect(
            self.task_bar_progress.hide_progress
        )
        self.tabs.theme_changed_signal.connect(self.update_theme)

    def update_theme(self):
        self.set_dark_mode(Options.Dark_Mode)

    def show_window(self):
        self.show_saved_window()

    def setup_tabs_layout(self):
        self.tabs_frame.setContentsMargins(0, 0, 0, 0)
        self.tabs_layout.setContentsMargins(9, 9, 9, 12)
        self.tabs_layout.addWidget(self.tabs)
        self.tabs_frame.setLayout(self.tabs_layout)

    def update_minimum_size(self):
        self.setMinimumSize(self.minimumSizeHint())

    def schedule_update_check(self) -> None:
        if not Options.Update_Check_Enabled or not Options.Update_Check_Auto:
            return
        QTimer.singleShot(4000, self.maybe_check_for_updates)

    def maybe_check_for_updates(self) -> None:
        if not Options.Update_Check_Enabled:
            return
        self.update_check.start()

    def on_update_check_finished(self, release: ReleaseInfo) -> None:
        current = get_current_version()
        if not should_notify(
            release.tag_name, current, Options.Update_Skipped_Version
        ):
            return
        if (
            GlobalSetting.MUXING_ON
            or QApplication.activeModalWidget() is not None
        ):
            if not self.update_deferred:
                self.update_deferred = True
                QTimer.singleShot(180000, self.maybe_check_for_updates)
            return
        update_dialog = UpdateAvailableDialog(
            current_version=current,
            latest_tag=release.tag_name,
            release_url=release.html_url,
            parent=self,
        )
        update_dialog.execute()

    def closeEvent(self, event: QCloseEvent):
        self.update_check.cancel()
        muxing_on = GlobalSetting.MUXING_ON
        if muxing_on:
            want_to_exit = check_if_exit_when_muxing_on()
            if want_to_exit:
                super().closeEvent(event)
            else:
                event.ignore()
            return
        option_selected = (
            len(GlobalSetting.VIDEO_FILES_LIST) > 0
            and not GlobalSetting.JOB_QUEUE_FINISHED
        )
        if option_selected:
            want_to_exit = check_if_exit_while_selected_one_option()
            if want_to_exit:
                super().closeEvent(event)
            else:
                event.ignore()
            return
        super().closeEvent(event)

    @staticmethod
    def check_if_need_to_show_choose_preset_dialog(parent):
        if Options.Choose_Preset_On_Startup:
            choose_preset_dialog = ChoosePresetDialog(
                preset_list=get_names_list_of_presets(),
                favorite_preset_id=Options.FavoritePresetId,
                parent=parent,
            )
            choose_preset_dialog.execute()
            selected_preset_id = Options.FavoritePresetId
            if choose_preset_dialog.chosen_index != -1:
                selected_preset_id = choose_preset_dialog.chosen_index
            Options.CurrentPreset = Options.DefaultPresets[selected_preset_id]
            if choose_preset_dialog.remember:
                Options.Choose_Preset_On_Startup = False
                Options.FavoritePresetId = selected_preset_id
                save_options()
            return True
        else:
            Options.CurrentPreset = Options.DefaultPresets[Options.FavoritePresetId]
            return False
