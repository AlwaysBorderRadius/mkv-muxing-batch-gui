import logging
import os
import shutil
import time
from os import makedirs
from pathlib import Path
from shutil import copy2

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPaintEvent, QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from packages.Startup import GlobalFiles, GlobalIcons
from packages.Startup.FileTitle import (
    FILE_TITLE_CUSTOM,
    is_file_title_setting_active,
)
from packages.Startup.I18n import tr
from packages.Startup.Options import Options
from packages.Tabs.GlobalSetting import (
    GlobalSetting,
    get_file_name_absolute_path,
    get_readable_filesize,
    old_tracks_delay_active,
    write_to_log_file,
)
from packages.Tabs.MuxSetting.Widgets.AudioTracksCheckableComboBox import (
    AudioTracksCheckableComboBox,
)
from packages.Tabs.MuxSetting.Widgets.ConfirmUsingMkvpropedit import (
    ConfirmUsingMkvpropedit,
)
from packages.Tabs.MuxSetting.Widgets.ControlQueueButton import ControlQueueButton
from packages.Tabs.MuxSetting.Widgets.FileTitleCustomLineEdit import (
    FileTitleCustomLineEdit,
)
from packages.Tabs.MuxSetting.Widgets.FileTitleSourceComboBox import (
    FileTitleSourceComboBox,
)
from packages.Tabs.MuxSetting.Widgets.JobQueueLayout import JobQueueLayout
from packages.Tabs.MuxSetting.Widgets.MakeThisAudioDefaultCheckBox import (
    MakeThisAudioDefaultCheckBox,
)
from packages.Tabs.MuxSetting.Widgets.MakeThisSubtitleDefaultCheckBox import (
    MakeThisSubtitleDefaultCheckBox,
)
from packages.Tabs.MuxSetting.Widgets.MakeThisTrackDefaultComboBox import (
    MakeThisTrackDefaultComboBox,
)
from packages.Tabs.MuxSetting.Widgets.NoSpaceWarningDialog import NoSpaceWarningDialog
from packages.Tabs.MuxSetting.Widgets.OnlyKeepThoseAudiosCheckBox import (
    OnlyKeepThoseAudiosCheckBox,
)
from packages.Tabs.MuxSetting.Widgets.OnlyKeepThoseSubtitlesCheckBox import (
    OnlyKeepThoseSubtitlesCheckBox,
)
from packages.Tabs.MuxSetting.Widgets.OverwriteFilesDialog import OverwriteFilesDialog
from packages.Tabs.MuxSetting.Widgets.SubtitleTracksCheckableComboBox import (
    SubtitleTracksCheckableComboBox,
)
from packages.Widgets.ErrorMuxingDialog import ErrorMuxingDialog
from packages.Widgets.FileNotFoundDialog import FileNotFoundDialog
from packages.Widgets.InvalidPathDialog import InvalidPathDialog
from packages.Widgets.NoSettingToApplyDialog import NoSettingToApplyDialog
from packages.Widgets.WarningDialog import WarningDialog

# noinspection PyAttributeOutsideInit


def get_time():
    t = time.time()
    return str(time.strftime("%Y_%m_%d_%H_%M_%S", time.localtime(t)))


def change_global_LogFilePath():
    t = get_time()
    log_file_name = "muxing_log_file_" + t + ".txt"
    GlobalFiles.MuxingLogFilePath = get_file_name_absolute_path(
        file_name=log_file_name, folder_path=GlobalFiles.MergeLogsFolderPath
    )


def check_is_there_subtitle_to_mux():
    for i in GlobalSetting.SUBTITLE_FILES_LIST.keys():
        if len(GlobalSetting.SUBTITLE_FILES_LIST[i]) > 0:
            return True
    return False


def check_is_there_audio_to_mux():
    for i in GlobalSetting.AUDIO_FILES_LIST.keys():
        if len(GlobalSetting.AUDIO_FILES_LIST[i]) > 0:
            return True
    return False


# noinspection PyAttributeOutsideInit
def check_if_at_least_one_muxing_setting_has_been_selected(window_parent):
    if (
        check_is_there_subtitle_to_mux()
        or check_is_there_audio_to_mux()
        or len(GlobalSetting.ATTACHMENT_FILES_LIST) > 0
        or len(GlobalSetting.ATTACHMENT_PATH_DATA_LIST) > 0
        or len(GlobalSetting.CHAPTER_FILES_LIST) > 0
        or GlobalSetting.CHAPTER_DISCARD_OLD
        or GlobalSetting.ATTACHMENT_DISCARD_OLD
        or GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_ENABLED
        or GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_ENABLED
        or GlobalSetting.MUX_SETTING_MAKE_THIS_AUDIO_DEFAULT_SEMI_ENABLED
        or GlobalSetting.MUX_SETTING_MAKE_THIS_AUDIO_DEFAULT_FULL_ENABLED
        or GlobalSetting.MUX_SETTING_MAKE_THIS_SUBTITLE_DEFAULT_SEMI_ENABLED
        or GlobalSetting.MUX_SETTING_MAKE_THIS_SUBTITLE_DEFAULT_FULL_ENABLED
        or GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_MODIFIED_ACTIVATED
        or GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_MODIFIED_ACTIVATED
        or GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_MODIFIED_ACTIVATED
        or GlobalSetting.VIDEO_DEFAULT_DURATION_FPS not in ["", "Default"]
        or is_file_title_setting_active(
            GlobalSetting.MUX_SETTING_FILE_TITLE_SOURCE,
            GlobalSetting.MUX_SETTING_FILE_TITLE_CUSTOM_TEXT,
        )
    ):
        return True
    else:
        no_setting_to_apply_dialog = NoSettingToApplyDialog(parent=window_parent)
        no_setting_to_apply_dialog.execute()
        if no_setting_to_apply_dialog.result == "Cancel":
            return False
        else:
            return True


def check_if_mkvpropedit_can_be_used():
    if (
        check_is_there_subtitle_to_mux()
        or check_is_there_audio_to_mux()
        or GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_ENABLED
        or GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_ENABLED
        or (not GlobalSetting.VIDEO_SOURCE_MKV_ONLY)
        or GlobalSetting.VIDEO_DEFAULT_DURATION_FPS not in ["", "Default"]
        or GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_REORDER_ACTIVATED
        or GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_DELETED_ACTIVATED
        or GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_REORDER_ACTIVATED
        or GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_DELETED_ACTIVATED
        or GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_REORDER_ACTIVATED
        or GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_DELETED_ACTIVATED
        or not GlobalSetting.VIDEO_SOURCE_MKV_ONLY
        or old_tracks_delay_active()
    ):
        return False
    return True


def check_if_mkvpropedit_wanted_to_be_used(window_parent):
    if check_if_mkvpropedit_can_be_used():
        confirm_dialog = ConfirmUsingMkvpropedit(parent=window_parent)
        confirm_dialog.execute()
        if confirm_dialog.result == "mkvpropedit":
            GlobalSetting.USE_MKVPROPEDIT = True
            return "Yes"
        elif confirm_dialog.result == "mkvmerge":
            GlobalSetting.USE_MKVPROPEDIT = False
            return "No"
        else:
            GlobalSetting.USE_MKVPROPEDIT = False
            return "Cancel"
    return "No"


def _safe_getsize(path) -> int:
    try:
        return os.path.getsize(path)
    except Exception:
        return 0


def get_approximate_size_of_output_of_job(job):
    file_size = 0
    if job.has_video:
        file_size += _safe_getsize(job.video_name_absolute)
    for subtitle_to_add in job.subtitle_name_absolute:
        file_size += _safe_getsize(subtitle_to_add)
    for audio_to_add in job.audio_name_absolute:
        file_size += _safe_getsize(audio_to_add)
    for attachment in job.attachments_absolute_path:
        file_size += _safe_getsize(attachment)
    if job.chapter_name_absolute != "":
        file_size += _safe_getsize(job.chapter_name_absolute)
    file_size += 10 * 1024 * 1024  # size add approximate for each file  [Added 10 MB]
    return file_size


class MuxSettingTab(QWidget):
    tab_clicked_signal = Signal()
    start_muxing_signal = Signal()
    update_task_bar_progress_signal = Signal(int)
    update_task_bar_paused_signal = Signal()
    update_task_bar_clear_signal = Signal()

    def __init__(self):
        super().__init__()
        self.create_widgets()
        self.setup_widgets()
        self.connect_signals()
        self.refresh_file_title_custom_line_edit()

    def connect_signals(self):
        self.tab_clicked_signal.connect(self.tab_clicked)

        self.destination_path_button.clicked.connect(
            self.open_select_destination_folder_dialog
        )

        self.only_keep_those_audios_checkBox.stateChanged.connect(
            self.only_keep_those_audios_multi_choose_comboBox.check_box_state_changed
        )

        self.only_keep_those_subtitles_checkBox.stateChanged.connect(
            self.only_keep_those_subtitles_multi_choose_comboBox.check_box_state_changed
        )

        self.make_this_audio_default_checkBox.disable_combo_box.connect(
            self.disable_make_this_audio_default_comboBox
        )

        self.make_this_subtitle_default_checkBox.disable_combo_box.connect(
            self.disable_make_this_subtitle_default_comboBox
        )

        self.control_queue_button.add_to_queue_clicked_signal.connect(
            self.add_to_queue_button_clicked
        )
        self.control_queue_button.start_multiplexing_clicked_signal.connect(
            self.start_multiplexing_button_clicked
        )
        self.control_queue_button.pause_multiplexing_clicked_signal.connect(
            self.pause_multiplexing_button_clicked
        )

        self.clear_job_queue_button.clicked.connect(self.clear_job_queue_button_clicked)

        self.only_keep_those_audios_multi_choose_comboBox.closeList.connect(
            self.only_keep_those_audios_close_list
        )

        self.only_keep_those_subtitles_multi_choose_comboBox.closeList.connect(
            self.only_keep_those_subtitles_close_list
        )

        self.make_this_audio_default_comboBox.currentTextChanged.connect(
            self.make_this_audio_default_comboBox_text_changed
        )

        self.make_this_subtitle_default_comboBox.currentTextChanged.connect(
            self.make_this_subtitle_default_comboBox_text_changed
        )

        self.abort_on_errors_checkBox.stateChanged.connect(
            self.abort_on_errors_state_changed
        )
        self.add_crc_checksum_checkBox.stateChanged.connect(
            self.add_crc_checksum_state_changed
        )
        self.remove_old_crc_checksum_checkBox.stateChanged.connect(
            self.remove_old_crc_checksum_state_changed
        )

        self.keep_log_file_checkBox.stateChanged.connect(self.keep_log_file_state_changed)
        self.file_title_source_comboBox.source_changed.connect(
            self.file_title_source_changed
        )
        self.job_queue_layout.update_task_bar_progress_signal.connect(
            self.update_task_bar_progress
        )
        self.job_queue_layout.paused_done_signal.connect(self.paused_done)
        self.job_queue_layout.cancel_done_signal.connect(self.cancel_done)
        self.job_queue_layout.finished_all_jobs_signal.connect(self.finished_all_jobs)
        self.job_queue_layout.pause_from_error_occurred_signal.connect(
            self.pause_multiplexing_from_error_button_clicked
        )

    def setup_widgets(self):
        self.setup_mux_setting_groupBox()
        self.setup_job_queue_groupBox()
        self.setup_destination_path_label()
        self.setup_destination_path_lineEdit()
        self.setup_destination_path_button()
        self.setup_file_title_label()
        self.setup_abort_on_errors_checkBox()
        self.setup_discard_old_attachments_checkBox()
        self.setup_keep_log_file_checkBox()
        self.setup_add_crc_checksum_checkBox()
        self.setup_remove_old_crc_checkBox()
        self.setup_clear_job_queue_button()
        self.setup_tool_tip_hint()
        self.setup_layouts()

    def setup_layouts(self):
        self.setup_MainLayout()
        self.mux_setting_groupBox.setLayout(self.mux_setting_layout)
        self.job_queue_groupBox.setLayout(self.job_queue_layout)
        self.setup_mux_tools_layout_first_row()
        self.setup_mux_tools_layout_second_row()
        self.setup_file_title_layout()
        self.setup_mux_setting_layout()
        self.setLayout(self.MainLayout)

    # noinspection PyAttributeOutsideInit
    def create_widgets(self):
        self.MainLayout = QVBoxLayout()
        self.mux_setting_groupBox = QGroupBox(self)
        self.job_queue_groupBox = QGroupBox(self)
        self.mux_setting_layout = QGridLayout()
        self.job_queue_layout = JobQueueLayout()
        self.destination_path_label = QLabel()
        self.destination_path_lineEdit = QLineEdit()
        self.destination_path_button = QPushButton()
        self.file_title_label = QLabel()
        self.file_title_source_comboBox = FileTitleSourceComboBox()
        self.file_title_custom_lineEdit = FileTitleCustomLineEdit()
        self.file_title_layout = QHBoxLayout()
        self.only_keep_those_audios_checkBox = OnlyKeepThoseAudiosCheckBox()
        self.only_keep_those_subtitles_checkBox = OnlyKeepThoseSubtitlesCheckBox()
        self.only_keep_those_audios_multi_choose_comboBox = AudioTracksCheckableComboBox()
        self.only_keep_those_subtitles_multi_choose_comboBox = (
            SubtitleTracksCheckableComboBox()
        )
        self.make_this_audio_default_checkBox = MakeThisAudioDefaultCheckBox()
        self.make_this_subtitle_default_checkBox = MakeThisSubtitleDefaultCheckBox()
        self.make_this_audio_default_comboBox = MakeThisTrackDefaultComboBox()
        self.make_this_subtitle_default_comboBox = MakeThisTrackDefaultComboBox()
        self.abort_on_errors_checkBox = QCheckBox()
        self.discard_old_attachments_checkBox = QCheckBox()
        self.keep_log_file_checkBox = QCheckBox()
        self.add_crc_checksum_checkBox = QCheckBox()
        self.remove_old_crc_checksum_checkBox = QCheckBox()
        self.control_queue_button = ControlQueueButton()
        self.clear_job_queue_button = QPushButton()
        self.mux_tools_layout_first_row = QHBoxLayout()
        self.mux_tools_layout_second_row = QHBoxLayout()
        self.job_queue_tools_layout = QHBoxLayout()

    def setup_mux_setting_layout(self):
        self.mux_setting_layout.addWidget(self.destination_path_label, 0, 0)
        self.mux_setting_layout.addWidget(self.destination_path_lineEdit, 0, 1)
        self.mux_setting_layout.addWidget(self.destination_path_button, 0, 2)
        self.mux_setting_layout.addWidget(self.only_keep_those_audios_checkBox, 1, 0)
        self.mux_setting_layout.addWidget(self.only_keep_those_subtitles_checkBox, 2, 0)
        self.mux_setting_layout.addLayout(self.mux_tools_layout_first_row, 1, 1)
        self.mux_setting_layout.addLayout(self.mux_tools_layout_second_row, 2, 1)
        self.mux_setting_layout.addWidget(self.file_title_label, 3, 0)
        self.mux_setting_layout.addLayout(self.file_title_layout, 3, 1, 1, 2)

    def setup_file_title_layout(self):
        self.file_title_layout.addWidget(self.file_title_source_comboBox)
        self.file_title_layout.addWidget(self.file_title_custom_lineEdit, 1)

    def setup_mux_tools_layout_first_row(self):
        self.h1 = QHBoxLayout()
        self.l1 = QLineEdit()
        self.l1.setPlaceholderText(tr("New Suffix"))
        self.c1 = QCheckBox("")
        self.h1.addWidget(self.c1)
        self.h1.addWidget(self.l1)
        self.mux_tools_layout_first_row.addWidget(
            self.only_keep_those_audios_multi_choose_comboBox, 2
        )
        self.mux_tools_layout_first_row.addWidget(
            self.make_this_audio_default_checkBox, 1
        )
        self.mux_tools_layout_first_row.addWidget(
            self.make_this_audio_default_comboBox, 2
        )
        self.mux_tools_layout_first_row.addWidget(self.add_crc_checksum_checkBox)
        self.mux_tools_layout_first_row.addWidget(self.abort_on_errors_checkBox, 1)
        # self.mux_tools_layout_first_row.addLayout(self.h1, 2)
        self.mux_tools_layout_first_row.addWidget(self.clear_job_queue_button, stretch=0)

    def setup_mux_tools_layout_second_row(self):
        self.mux_tools_layout_second_row.addWidget(
            self.only_keep_those_subtitles_multi_choose_comboBox, 2
        )
        self.mux_tools_layout_second_row.addWidget(
            self.make_this_subtitle_default_checkBox, 1
        )
        self.mux_tools_layout_second_row.addWidget(
            self.make_this_subtitle_default_comboBox, 2
        )
        self.mux_tools_layout_second_row.addWidget(
            self.remove_old_crc_checksum_checkBox, 1
        )
        self.mux_tools_layout_second_row.addWidget(self.keep_log_file_checkBox)
        self.mux_tools_layout_second_row.addWidget(self.control_queue_button)

    def setup_clear_job_queue_button(self):
        self.clear_job_queue_button.setText(tr("Clear All"))
        self.clear_job_queue_button.setIcon(GlobalIcons.CleanIcon)
        self.clear_job_queue_button.setDisabled(True)

    def setup_add_crc_checksum_checkBox(self):
        self.add_crc_checksum_checkBox.setText(tr("Add CRC checksum"))
        self.add_crc_checksum_checkBox.setToolTip(
            tr("Add CRC checksum to the end of output file's name")
        )

    def setup_remove_old_crc_checkBox(self):
        self.remove_old_crc_checksum_checkBox.setText(tr("Remove Old CRC   "))
        self.remove_old_crc_checksum_checkBox.setToolTip(
            tr(
                "Remove Old CRC from the end of the file (will do nothing if there is "
                "none)"
            )
        )

    def setup_keep_log_file_checkBox(self):
        self.keep_log_file_checkBox.setText(tr("Keep Log File"))
        self.keep_log_file_checkBox.setToolTip(
            tr(
                "Copy the muxing log file into the destination folder after "
                "finished muxing (not used in overwrite mode: leave the "
                "destination empty)"
            )
        )

    def setup_discard_old_attachments_checkBox(self):
        self.discard_old_attachments_checkBox.setText(tr("Discard Old Attachments "))

    def setup_abort_on_errors_checkBox(self):
        self.abort_on_errors_checkBox.setText(tr("Abort On Errors"))
        self.abort_on_errors_checkBox.setSizePolicy(
            QSizePolicy.Fixed, QSizePolicy.Preferred
        )

    def setup_destination_path_button(self):
        self.destination_path_button.setIcon(GlobalIcons.SelectFolderIcon)

    def setup_destination_path_lineEdit(self):
        self.destination_path_lineEdit.setPlaceholderText(
            tr(
                "Enter Destination Folder Path [Leave Empty For Overwrite "
                "Source Files]"
            )
        )
        self.destination_path_lineEdit.setClearButtonEnabled(True)

    def setup_destination_path_label(self):
        self.destination_path_label.setText(tr("Videos Destination Folder :"))

    def setup_file_title_label(self):
        self.file_title_label.setText(tr("File Title :"))

    def setup_MainLayout(self):
        self.MainLayout.addWidget(self.mux_setting_groupBox)
        self.MainLayout.addWidget(self.job_queue_groupBox)

    def setup_job_queue_groupBox(self):
        self.job_queue_groupBox.setTitle(tr("Job Queue"))

    def setup_mux_setting_groupBox(self):
        self.mux_setting_groupBox.setTitle(tr("Mux Setting"))

    def paintEvent(self, event: QPaintEvent):
        self.update_widgets_size()
        super().paintEvent(event)

    def resizeEvent(self, event: QResizeEvent):
        self.job_queue_layout.update_layout()
        super().resizeEvent(event)

    def update_widgets_size(self):
        self.only_keep_those_subtitles_multi_choose_comboBox.resize(
            self.only_keep_those_audios_multi_choose_comboBox.width(),
            self.only_keep_those_audios_multi_choose_comboBox.height(),
        )

        self.make_this_subtitle_default_checkBox.resize(
            self.make_this_audio_default_checkBox.width(),
            self.make_this_audio_default_checkBox.height(),
        )
        self.make_this_subtitle_default_checkBox.move(
            self.make_this_audio_default_checkBox.x(),
            self.make_this_subtitle_default_checkBox.y(),
        )

        self.make_this_subtitle_default_comboBox.resize(
            self.make_this_audio_default_comboBox.width(),
            self.make_this_audio_default_comboBox.height(),
        )
        self.make_this_subtitle_default_comboBox.move(
            self.make_this_audio_default_comboBox.x(),
            self.make_this_subtitle_default_comboBox.y(),
        )

        self.remove_old_crc_checksum_checkBox.move(
            self.add_crc_checksum_checkBox.x(),
            self.add_crc_checksum_checkBox.y()
            + self.add_crc_checksum_checkBox.height()
            + 9,
        )
        self.keep_log_file_checkBox.move(
            self.abort_on_errors_checkBox.x(),
            self.abort_on_errors_checkBox.y()
            + self.abort_on_errors_checkBox.height()
            + 8,
        )
        self.control_queue_button.move(
            self.clear_job_queue_button.x(),
            self.clear_job_queue_button.y() + self.clear_job_queue_button.height() + 5,
        )

        self.clear_job_queue_button.resize(
            self.control_queue_button.width(),
            self.control_queue_button.height(),
        )
        self.clear_job_queue_button.setFixedWidth(self.control_queue_button.width())

    def open_select_destination_folder_dialog(self):
        temp_folder_path = QFileDialog.getExistingDirectory(
            self,
            caption=tr("Choose Destination Folder"),
            dir=GlobalSetting.LAST_DIRECTORY_PATH,
        )
        if temp_folder_path == "" or temp_folder_path.isspace():
            return
        elif Path(temp_folder_path) in GlobalSetting.VIDEO_SOURCE_PATHS:
            invalid_dialog = InvalidPathDialog(
                error_message=tr(
                    "Some Source and destination videos are in the same folder"
                ),
                parent=self,
            )
            invalid_dialog.execute()
            return
        else:
            self.destination_path_lineEdit.setText(str(Path(temp_folder_path)))
            GlobalSetting.LAST_DIRECTORY_PATH = self.destination_path_lineEdit.text()
            GlobalSetting.DESTINATION_FOLDER_PATH = self.destination_path_lineEdit.text()

    def check_destination_path(self):
        # NOTE: OVERWRITE_SOURCE_FILES is reset in
        # start_multiplexing_button_clicked (single reset point), not here.
        temp_destination_path = self.destination_path_lineEdit.text()
        try:
            if temp_destination_path == "" or temp_destination_path.isspace():
                overwrite_dialog = OverwriteFilesDialog(parent=self)
                overwrite_dialog.execute()
                if overwrite_dialog.result == "Overwrite":
                    GlobalSetting.OVERWRITE_SOURCE_FILES = True
                    GlobalSetting.RANDOM_OUTPUT_SUFFIX = str(int(time.time()))
                    return True
                else:
                    return False
            # check if system is windows so path must have # SOME_LETTER:\
            if os.name == "nt":
                if (
                    temp_destination_path[1:3] != ":\\"
                    and self.destination_path_lineEdit.text()[1:3] != ":/"
                    and not temp_destination_path.startswith("\\\\")
                ):
                    raise Exception(
                        f"[WinError 999] Not a valid path : '{temp_destination_path}'"
                    )
            ## test if i can write into this path:
            makedirs(temp_destination_path, exist_ok=True)
            test_file_name = str(time.time()) + ".txt"
            test_file_name_absolute = os.path.join(
                Path(temp_destination_path), Path(test_file_name)
            )
            try:
                with open(test_file_name_absolute, "w+") as test_file:
                    test_file.write("Test")
                os.remove(test_file_name_absolute)
            except Exception as e:
                write_to_log_file(e)
                invalid_dialog = InvalidPathDialog(
                    window_title=tr("Permission Denied"),
                    error_message=tr(
                        "MKV Muxing Batch GUI lacks write "
                        "permissions on Destination folder"
                    ),
                    parent=self,
                )
                invalid_dialog.execute()
                self.destination_path_lineEdit.setText(
                    GlobalSetting.DESTINATION_FOLDER_PATH
                )
                return False
        except Exception as e:
            write_to_log_file(e)
            error_message = ""
            if temp_destination_path == "[Empty Path]":
                error_message = tr("Enter a valid destination path")
            else:
                error_message = temp_destination_path + tr("\nisn't a valid path!")
            if str(e).find("WinError 999") == -1 and str(e).find("WinError 998") == -1:
                error_message = str(e)
            invalid_dialog = InvalidPathDialog(error_message=error_message, parent=self)
            invalid_dialog.execute()
            self.destination_path_lineEdit.setText(GlobalSetting.DESTINATION_FOLDER_PATH)
            return False
        if Path(temp_destination_path) in GlobalSetting.VIDEO_SOURCE_PATHS:
            invalid_dialog = InvalidPathDialog(
                error_message=tr(
                    "Some Source and destination videos are in the same folder"
                ),
                parent=self,
            )
            invalid_dialog.execute()
            self.destination_path_lineEdit.setText(GlobalSetting.DESTINATION_FOLDER_PATH)
            return False
        GlobalSetting.DESTINATION_FOLDER_PATH = temp_destination_path
        return True

    def check_available_space(self):
        if GlobalSetting.USE_MKVPROPEDIT:
            try:
                for job in self.job_queue_layout.table.data:
                    if not job.done or (
                        job.error_occurred
                        and job.muxing_message.find("There is not enough space") != -1
                    ):
                        file_size = 0
                        for attachment in job.attachments_absolute_path:
                            file_size += _safe_getsize(attachment)
                        if job.chapter_name_absolute != "":
                            file_size += _safe_getsize(job.chapter_name_absolute)
                        needed_space = file_size
                        if job.has_video and job.video_name_absolute:
                            free_space = shutil.disk_usage(
                                path=os.path.dirname(job.video_name_absolute)
                            ).free
                        else:
                            free_space = shutil.disk_usage(
                                path=GlobalSetting.DESTINATION_FOLDER_PATH
                            ).free
                        readable_needed_space = get_readable_filesize(needed_space)
                        readable_free_space = get_readable_filesize(free_space)
                        if free_space - needed_space <= 1024:
                            low_space_warning_dialog = NoSpaceWarningDialog(
                                warning_message=tr(
                                    "You need about [{needed}] for muxing file: "
                                    "{file}.\nCurrent free space [{free}]",
                                    needed=readable_needed_space,
                                    file=job.video_name,
                                    free=readable_free_space,
                                ),
                                window_title=tr("Low Disk Space"),
                                parent=self,
                            )
                            low_space_warning_dialog.execute()
                            if low_space_warning_dialog.result != "Muxing":
                                return False
                return True
            except Exception as e:
                write_to_log_file(e)
                return True
        if GlobalSetting.OVERWRITE_SOURCE_FILES:
            try:
                for job in self.job_queue_layout.table.data:
                    if not job.done or (
                        job.error_occurred
                        and job.muxing_message.find("There is not enough space") != -1
                    ):
                        file_size = get_approximate_size_of_output_of_job(job)
                        needed_space = file_size
                        if job.has_video and job.video_name_absolute:
                            free_space = shutil.disk_usage(
                                path=os.path.dirname(job.video_name_absolute)
                            ).free
                        else:
                            free_space = shutil.disk_usage(
                                path=GlobalSetting.DESTINATION_FOLDER_PATH
                            ).free
                        readable_needed_space = get_readable_filesize(needed_space)
                        readable_free_space = get_readable_filesize(free_space)
                        if free_space - needed_space <= 1024:
                            low_space_warning_dialog = NoSpaceWarningDialog(
                                warning_message=tr(
                                    "You need about [{needed}] for muxing file: "
                                    "{file}.\nCurrent free space [{free}]",
                                    needed=readable_needed_space,
                                    file=job.video_name,
                                    free=readable_free_space,
                                ),
                                window_title=tr("Low Disk Space"),
                                parent=self,
                            )
                            low_space_warning_dialog.execute()
                            if low_space_warning_dialog.result != "Muxing":
                                return False
                return True
            except Exception as e:
                write_to_log_file(e)
                return True
        else:
            try:
                free_space = shutil.disk_usage(
                    path=GlobalSetting.DESTINATION_FOLDER_PATH
                ).free
                needed_space = 0
                for job in self.job_queue_layout.table.data:
                    if not job.done or (
                        job.error_occurred
                        and job.muxing_message.find("There is not enough space") != -1
                    ):
                        file_size = get_approximate_size_of_output_of_job(job)
                        needed_space += file_size
                readable_needed_space = get_readable_filesize(needed_space)
                readable_free_space = get_readable_filesize(free_space)
                if free_space - needed_space <= 1024:
                    low_space_warning_dialog = NoSpaceWarningDialog(
                        warning_message=tr(
                            "You need about [{needed}] for muxing your files.\n"
                            "Current free space [{free}]",
                            needed=readable_needed_space,
                            free=readable_free_space,
                        ),
                        window_title=tr("Low Disk Space"),
                        parent=self,
                    )
                    low_space_warning_dialog.execute()
                    return low_space_warning_dialog.result == "Muxing"
                return True
            except Exception as e:
                write_to_log_file(e)
                return True

    def setup_tool_tip_hint(self):
        self.only_keep_those_subtitles_multi_choose_comboBox.set_tool_tip_hint()
        self.only_keep_those_audios_multi_choose_comboBox.set_tool_tip_hint()
        self.make_this_subtitle_default_checkBox.set_tool_tip_hint_no_check()
        self.make_this_audio_default_checkBox.set_tool_tip_hint_no_check()

    def file_title_source_changed(self, _source):
        self.refresh_file_title_custom_line_edit()

    def refresh_file_title_custom_line_edit(self):
        is_queue_editable = self.file_title_source_comboBox.isEnabled()
        custom_selected = GlobalSetting.MUX_SETTING_FILE_TITLE_SOURCE == FILE_TITLE_CUSTOM
        if not is_queue_editable:
            self.file_title_custom_lineEdit.setDisabled(True)
            self.file_title_custom_lineEdit.setToolTip(
                "<nobr>" + GlobalSetting.DISABLE_TOOLTIP
            )
            return
        self.file_title_custom_lineEdit.setEnabled(custom_selected)
        if custom_selected:
            self.file_title_custom_lineEdit.setToolTip(
                tr(
                    "<nobr>File Title text applied to every output file "
                    "when mode is <b>Custom text</b>"
                )
            )
        else:
            self.file_title_custom_lineEdit.setToolTip(
                tr(
                    "<nobr>Enable <b>Custom text</b> as File Title mode to edit this field"
                )
            )

    def add_to_queue_button_clicked(self):
        self.job_queue_layout.setup_queue()
        self.show_subtitle_sync_warnings()
        self.enable_muxing_setting()
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            self.disable_editable_widgets()
            self.control_queue_button.set_state_start_multiplexing()
            self.clear_job_queue_button.setDisabled(False)
            change_global_LogFilePath()
        else:
            self.enable_editable_widgets()
            self.setup_enable_options_based_on_global_state()

    def show_subtitle_sync_warnings(self):
        warnings = self.job_queue_layout.table.subtitle_sync_warnings
        if not warnings:
            return
        unique_warnings = list(dict.fromkeys(warnings))
        warning_dialog = WarningDialog(
            window_title=tr("Subtitle Start-Time Sync"),
            info_message=tr("Some subtitles could not be synchronized:\n\n")
            + "\n".join(unique_warnings),
            parent=self,
        )
        warning_dialog.execute_wth_no_block()

    def tab_clicked(self):
        self.job_queue_layout.show_necessary_table_columns()
        self.setup_enable_options_based_on_global_state()
        self.setup_tracks_to_be_chosen_mkv_only_options()

    def setup_tracks_to_be_chosen_mkv_only_options(self):
        self.only_keep_those_subtitles_multi_choose_comboBox.refresh_tracks()
        self.only_keep_those_audios_multi_choose_comboBox.refresh_tracks()
        self.make_this_subtitle_default_comboBox.refresh_tracks(
            new_list=GlobalSetting.MUX_SETTING_SUBTITLE_TRACKS_LIST
        )
        self.make_this_audio_default_comboBox.refresh_tracks(
            new_list=GlobalSetting.MUX_SETTING_AUDIO_TRACKS_LIST
        )

    def setup_enable_options_based_on_global_state(self):
        if GlobalSetting.JOB_QUEUE_EMPTY:
            if (
                GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_MODIFIED_ACTIVATED
                or GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_MODIFIED_ACTIVATED
            ):
                if GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_MODIFIED_ACTIVATED:
                    disable_reason = tr(
                        "Because you have modified some subtitle tracks in "
                        "<b>Modify Old Tracks</b> option in Video Tab "
                    )
                    disabled_tip = tr("<b>[Disabled]</b> {reason}", reason=disable_reason)
                    self.only_keep_those_subtitles_checkBox.setCheckState(
                        Qt.CheckState.Unchecked
                    )
                    self.only_keep_those_subtitles_checkBox.setEnabled(False)
                    self.make_this_subtitle_default_checkBox.setEnabled(False)
                    self.make_this_subtitle_default_checkBox.setCheckState(
                        Qt.CheckState.Unchecked
                    )
                    self.only_keep_those_subtitles_checkBox.setToolTip(disabled_tip)
                    self.make_this_subtitle_default_checkBox.setToolTip(disabled_tip)
                    self.make_this_subtitle_default_comboBox.setToolTip(disabled_tip)
                    self.only_keep_those_subtitles_multi_choose_comboBox.setToolTip(
                        disabled_tip
                    )
                if GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_MODIFIED_ACTIVATED:
                    disable_reason = tr(
                        "Because you have modified some audio tracks in "
                        "<b>Modify Old Tracks</b> option in Video Tab "
                    )
                    disabled_tip = tr("<b>[Disabled]</b> {reason}", reason=disable_reason)
                    self.only_keep_those_audios_checkBox.setCheckState(
                        Qt.CheckState.Unchecked
                    )
                    self.make_this_audio_default_checkBox.setCheckState(
                        Qt.CheckState.Unchecked
                    )
                    self.only_keep_those_audios_checkBox.setEnabled(False)
                    self.make_this_audio_default_checkBox.setEnabled(False)
                    self.only_keep_those_audios_checkBox.setToolTip(disabled_tip)
                    self.make_this_audio_default_checkBox.setToolTip(disabled_tip)
                    self.make_this_audio_default_comboBox.setToolTip(disabled_tip)
                    self.only_keep_those_audios_multi_choose_comboBox.setToolTip(
                        disabled_tip
                    )

            else:
                self.only_keep_those_audios_checkBox.setEnabled(True)
                self.only_keep_those_subtitles_checkBox.setEnabled(True)
                self.make_this_audio_default_checkBox.setEnabled(True)
                self.make_this_subtitle_default_checkBox.setEnabled(True)
                self.only_keep_those_audios_checkBox.setToolTip("")
                self.only_keep_those_subtitles_checkBox.setToolTip("")
                self.make_this_audio_default_comboBox.setToolTip("")
                self.make_this_subtitle_default_comboBox.setToolTip("")
                self.setup_tool_tip_hint()

    def clear_job_queue_button_clicked(self):
        self.job_queue_layout.clear_queue()
        self.control_queue_button.set_state_add_to_queue()
        self.clear_job_queue_button.setDisabled(True)
        self.control_queue_button.setDisabled(False)
        GlobalSetting.JOB_QUEUE_FINISHED = False
        self.enable_editable_widgets()
        self.enable_muxing_setting()
        self.setup_enable_options_based_on_global_state()
        self.update_task_bar_clear_signal.emit()

    def disable_editable_widgets(self):
        self.only_keep_those_subtitles_checkBox.setEnabled(False)
        self.only_keep_those_subtitles_multi_choose_comboBox.setEnabled(False)
        self.only_keep_those_audios_checkBox.setEnabled(False)
        self.only_keep_those_audios_multi_choose_comboBox.setEnabled(False)
        self.make_this_subtitle_default_checkBox.setEnabled(False)
        self.make_this_subtitle_default_comboBox.setEnabled(False)
        self.make_this_audio_default_checkBox.setEnabled(False)
        self.make_this_audio_default_comboBox.setEnabled(False)
        self.add_crc_checksum_checkBox.setEnabled(False)
        self.remove_old_crc_checksum_checkBox.setEnabled(False)
        self.file_title_source_comboBox.setDisabled(True)
        self.refresh_file_title_custom_line_edit()

    def enable_editable_widgets(self):
        self.only_keep_those_subtitles_checkBox.setEnabled(True)
        self.only_keep_those_subtitles_multi_choose_comboBox.setEnabled(
            self.only_keep_those_subtitles_checkBox.isChecked()
        )
        self.only_keep_those_audios_checkBox.setEnabled(True)
        self.only_keep_those_audios_multi_choose_comboBox.setEnabled(
            self.only_keep_those_audios_checkBox.isChecked()
        )
        self.make_this_subtitle_default_checkBox.setEnabled(True)
        self.make_this_subtitle_default_comboBox.setEnabled(
            self.make_this_subtitle_default_checkBox.isChecked()
        )
        self.make_this_audio_default_checkBox.setEnabled(True)
        self.make_this_audio_default_comboBox.setEnabled(
            self.make_this_audio_default_checkBox.isChecked()
        )
        self.add_crc_checksum_checkBox.setEnabled(True)
        self.remove_old_crc_checksum_checkBox.setEnabled(True)
        self.file_title_source_comboBox.setEnabled(True)
        self.refresh_file_title_custom_line_edit()

    def only_keep_those_audios_close_list(self):
        GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_LANGUAGES = (
            self.only_keep_those_audios_multi_choose_comboBox.tracks_language
        )
        GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_IDS = (
            self.only_keep_those_audios_multi_choose_comboBox.tracks_id
        )
        GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_NAMES = (
            self.only_keep_those_audios_multi_choose_comboBox.tracks_name
        )

    def only_keep_those_subtitles_close_list(self):
        GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_LANGUAGES = (
            self.only_keep_those_subtitles_multi_choose_comboBox.tracks_language
        )
        GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_IDS = (
            self.only_keep_those_subtitles_multi_choose_comboBox.tracks_id
        )
        GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_NAMES = (
            self.only_keep_those_subtitles_multi_choose_comboBox.tracks_name
        )

    def disable_make_this_subtitle_default_comboBox(self, state):
        self.make_this_subtitle_default_comboBox.setDisabled(state)
        if state:
            self.make_this_subtitle_default_comboBox.setCurrentIndex(-1)
            self.make_this_subtitle_default_comboBox.current_text = ""
            self.make_this_subtitle_default_comboBox.update_shown_text()

    def disable_make_this_audio_default_comboBox(self, state):
        self.make_this_audio_default_comboBox.setDisabled(state)
        if state:
            self.make_this_audio_default_comboBox.setCurrentIndex(-1)
            self.make_this_audio_default_comboBox.current_text = ""
            self.make_this_audio_default_comboBox.update_shown_text()

    def make_this_audio_default_comboBox_text_changed(self):
        GlobalSetting.MUX_SETTING_MAKE_THIS_AUDIO_DEFAULT_TRACK = str(
            self.make_this_audio_default_comboBox.current_text
        )

    def make_this_subtitle_default_comboBox_text_changed(self):
        GlobalSetting.MUX_SETTING_MAKE_THIS_SUBTITLE_DEFAULT_TRACK = str(
            self.make_this_subtitle_default_comboBox.current_text
        )

    def update_task_bar_progress(self, new_progress):
        self.update_task_bar_progress_signal.emit(new_progress)

    def enable_muxing_setting(self):
        self.destination_path_lineEdit.setEnabled(True)
        self.destination_path_button.setEnabled(True)
        self.abort_on_errors_checkBox.setEnabled(True)
        self.keep_log_file_checkBox.setEnabled(True)

    def disable_muxing_setting(self):
        self.destination_path_lineEdit.setEnabled(False)
        self.destination_path_button.setEnabled(False)
        self.abort_on_errors_checkBox.setEnabled(False)
        self.keep_log_file_checkBox.setEnabled(False)

    @staticmethod
    def abort_on_errors_state_changed(state):
        GlobalSetting.MUX_SETTING_ABORT_ON_ERRORS = bool(state)

    def add_crc_checksum_state_changed(self, state):
        if state:
            GlobalSetting.MUX_SETTING_ADD_CRC = True
            GlobalSetting.MUX_SETTING_REMOVE_OLD_CRC = True
            self.remove_old_crc_checksum_checkBox.setChecked(True)
        else:
            GlobalSetting.MUX_SETTING_ADD_CRC = False

    def remove_old_crc_checksum_state_changed(self, state):
        if state:
            GlobalSetting.MUX_SETTING_REMOVE_OLD_CRC = True
        else:
            GlobalSetting.MUX_SETTING_ADD_CRC = False
            GlobalSetting.MUX_SETTING_REMOVE_OLD_CRC = False
            self.add_crc_checksum_checkBox.setChecked(False)

    @staticmethod
    def keep_log_file_state_changed(state):
        GlobalSetting.MUX_SETTING_KEEP_LOG_FILE = bool(state)

    def start_multiplexing_button_clicked(self):
        # Reset per-mux decisions: a previous fast or overwrite mux must
        # never leak its mode into this one. check_if_mkvpropedit_wanted_to
        # be_used sets USE_MKVPROPEDIT fresh (dialog) or leaves it False
        # (external tracks -> mkvmerge). OVERWRITE_SOURCE_FILES is reset
        # here (not in check_destination_path) because fast muxes skip that
        # check, so a stale True would wrongly suppress the keep-log copy.
        GlobalSetting.USE_MKVPROPEDIT = False
        GlobalSetting.OVERWRITE_SOURCE_FILES = False
        mkvpropedit_wanted_to_be_used = check_if_mkvpropedit_wanted_to_be_used(
            window_parent=self
        )
        if mkvpropedit_wanted_to_be_used == "Cancel":
            return
        if not GlobalSetting.USE_MKVPROPEDIT:
            destination_path_valid = self.check_destination_path()
            if not destination_path_valid:
                return
        confirm_muxing = check_if_at_least_one_muxing_setting_has_been_selected(
            window_parent=self
        )
        if not confirm_muxing:
            return
        is_there_enough_space = self.check_available_space()
        if not is_there_enough_space:
            return
        all_input_videos_are_found = self.check_if_all_input_videos_are_found()
        if not all_input_videos_are_found:
            return
        self.setup_log_file()
        self.control_queue_button.set_state_pause_multiplexing()
        self.disable_muxing_setting()
        self.job_queue_layout.start_muxing()
        self.start_muxing_signal.emit()
        self.clear_job_queue_button.setDisabled(True)

    def _get_fast_only_log_destination(self) -> str | None:
        """Source folder for fast-only sessions, else None.

        Fast (mkvpropedit) muxes edit files in place, so the log belongs
        next to the sources. Only when every queued job used mkvpropedit
        and all sources share one folder. Mixed sessions (any mkvmerge
        output) keep using the destination folder for a single copy.
        """
        try:
            jobs = self.job_queue_layout.table.data
        except AttributeError:
            return None
        if not jobs:
            return None
        if not all(getattr(job, "used_mkvpropedit", False) for job in jobs):
            return None
        source_dirs = {
            os.path.dirname(str(job.video_name_absolute))
            for job in jobs
            if getattr(job, "video_name_absolute", "")
        }
        source_dirs.discard("")
        if len(source_dirs) != 1:
            return None
        fast_dir = next(iter(source_dirs))
        if fast_dir and os.path.isdir(fast_dir):
            return fast_dir
        return None

    def check_if_want_to_keep_log_file(self):
        if not GlobalSetting.MUX_SETTING_KEEP_LOG_FILE:
            return
        if GlobalSetting.OVERWRITE_SOURCE_FILES:
            # Overwrite mode has no separate destination folder; the mux
            # log stays at its AppData location, nothing to copy.
            return
        fast_dir = self._get_fast_only_log_destination()
        if fast_dir is not None:
            try:
                copy2(GlobalFiles.MuxingLogFilePath, fast_dir)
                logging.info("Muxing log copied to source folder: %s", fast_dir)
            except OSError as e:
                write_to_log_file(e)
                error_dialog = ErrorMuxingDialog(
                    window_title=tr("Permission Denied"),
                    info_message=tr(
                        "Can't save log file, MKV Muxing Batch GUI lacks write "
                        "permissions on Source folder"
                    ),
                    parent=self,
                )
                error_dialog.execute()
            return
        destination = GlobalSetting.DESTINATION_FOLDER_PATH
        if not destination:
            # Fast (mkvpropedit) muxes skip check_destination_path, so the
            # global may still be empty even with a default shown in the UI.
            destination = self.destination_path_lineEdit.text().strip()
            if destination:
                GlobalSetting.DESTINATION_FOLDER_PATH = destination
        if not destination or not os.path.isdir(destination):
            error_dialog = ErrorMuxingDialog(
                window_title=tr("Log File Not Saved"),
                info_message=tr(
                    "Can't save log file: the destination folder does "
                    "not exist or is not set.\nThe muxing log is still available at:\n"
                )
                + str(GlobalFiles.MuxingLogFilePath),
                parent=self,
            )
            error_dialog.execute()
            return
        try:
            copy2(
                GlobalFiles.MuxingLogFilePath,
                destination,
            )
            logging.info("Muxing log copied to destination folder: %s", destination)
        except OSError as e:
            write_to_log_file(e)
            error_dialog = ErrorMuxingDialog(
                window_title=tr("Permission Denied"),
                info_message=tr(
                    "Can't save log file, MKV Muxing Batch GUI lacks write "
                    "permissions on Destination folder"
                ),
                parent=self,
            )
            error_dialog.execute()

    def pause_multiplexing_button_clicked(self):
        self.job_queue_layout.pause_muxing()
        self.control_queue_button.setDisabled(True)
        self.control_queue_button.set_state_pausing_multiplexing()

    def pause_multiplexing_from_error_button_clicked(self):
        self.job_queue_layout.pause_muxing()
        self.control_queue_button.setDisabled(True)
        self.control_queue_button.set_state_pausing_multiplexing()

    def paused_done(self):
        self.control_queue_button.set_state_resume_multiplexing()
        self.clear_job_queue_button.setDisabled(False)
        self.control_queue_button.setDisabled(False)
        self.update_task_bar_paused_signal.emit()

    def cancel_done(self):
        self.disable_editable_widgets()
        self.enable_muxing_setting()
        self.control_queue_button.set_state_start_multiplexing()
        self.clear_job_queue_button.setDisabled(False)
        change_global_LogFilePath()

    def finished_all_jobs(self):
        GlobalSetting.JOB_QUEUE_EMPTY = True
        GlobalSetting.JOB_QUEUE_FINISHED = True
        # Prepared substitutions were consumed by this mux: drop them so
        # the refresh below unlocks the subtitle tabs instead of re-locking.
        from packages.Tabs.SubtitleTab.Widgets.Compare.replace_store import (
            clear_all_replace,
        )

        clear_all_replace()
        self.enable_editable_widgets()
        self.enable_muxing_setting()
        self.setup_enable_options_based_on_global_state()
        self.control_queue_button.set_state_start_multiplexing()
        self.control_queue_button.setDisabled(True)
        self.clear_job_queue_button.setDisabled(False)
        self.update_task_bar_clear_signal.emit()
        self.check_if_want_to_keep_log_file()

    def check_if_all_input_videos_are_found(self):
        for video_file in GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST:
            if not Path.is_file(Path(video_file)):
                invalid_dialog = FileNotFoundDialog(
                    window_title=tr("File Not Found"),
                    error_message=tr('File: "') + video_file + tr('" is not found'),
                    parent=self,
                )
                invalid_dialog.execute()
                return False
        return True

    def setup_log_file(self):
        if self.control_queue_button.state == "START":
            open(GlobalFiles.MuxingLogFilePath, "w+").close()

    def set_default_directory(self):
        self.destination_path_lineEdit.setText(
            Options.CurrentPreset.Default_Destination_Directory
        )

    def set_preset_options(self):
        self.set_default_directory()

    def update_theme_mode_state(self):
        self.make_this_audio_default_comboBox.update_theme_mode_state()
        self.make_this_subtitle_default_comboBox.update_theme_mode_state()
        self.file_title_source_comboBox.update_theme_mode_state()
