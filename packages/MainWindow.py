from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent, Qt
from PySide6.QtWidgets import QApplication, QFrame, QVBoxLayout

from packages.Startup import GlobalIcons
from packages.Startup.GlobalFiles import MKVMERGE_VERSION, Use_System_PG
from packages.Startup.InitializeScreenResolution import height_factor, width_factor
from packages.Startup.Options import Options, get_names_list_of_presets, save_options
from packages.Startup.Updater import (
    CombinedResult,
    CombinedUpdateCheck,
    get_current_version,
    parse_mkvmerge_version,
    today_iso,
    tools_check_due,
)
from packages.Startup.Version import RELEASE_SUFFIX, VERSION
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SettingTab.Widgets.UpdateAvailableDialog import (
    UpdateAvailableDialog,
    build_update_items,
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
        self.update_checker = CombinedUpdateCheck(parent=self)
        self.update_checker.done.connect(self.on_updates_done)
        self.update_retries = 0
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
        tool_version = parse_mkvmerge_version(MKVMERGE_VERSION)
        include_tools = (
            Options.Update_Check_Tools_Enabled
            and bool(tool_version)
            and tools_check_due(Options.Update_Tools_Last_Check)
        )
        self.update_checker.start(
            include_tools=include_tools, tool_version=tool_version
        )

    def tools_title(self) -> str:
        if Use_System_PG:
            return "MKVToolNix (system)"
        return "MKVToolNix (portable)"

    def on_updates_done(self, result: CombinedResult) -> None:
        needs_save = False
        if result.tools_info is not None:
            today = today_iso()
            if Options.Update_Tools_Last_Check != today:
                Options.Update_Tools_Last_Check = today
                needs_save = True
        items = build_update_items(
            app_release=result.app_release,
            app_skipped=Options.Update_Skipped_Version,
            tools_info=result.tools_info,
            tools_skipped=Options.Update_Tools_Skipped_Version,
            tools_title=self.tools_title(),
            current_version=get_current_version(),
        )
        if not items:
            if needs_save:
                save_options()
            return
        if (
            GlobalSetting.MUXING_ON
            or QApplication.activeModalWidget() is not None
        ):
            if needs_save:
                save_options()
            if self.update_retries < 3:
                self.update_retries += 1
                QTimer.singleShot(180000, self.maybe_check_for_updates)
            return
        self.update_retries = 0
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

    def closeEvent(self, event: QCloseEvent):
        self.update_checker.cancel()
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
