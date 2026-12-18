import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent, QShowEvent
from PySide6.QtWidgets import QGridLayout, QGroupBox, QHBoxLayout, QLabel, QWidget

from packages.Startup.I18n import tr
from packages.Startup.Options import Options
from packages.Startup.SetupThems import get_dark_palette, get_light_palette
from packages.Tabs.AttachmentTab import FontAnalysis
from packages.Tabs.GlobalSetting import (
    GlobalSetting,
    get_files_names_absolute_list,
    sort_names_like_windows,
)
from packages.Tabs.SubtitleTab.Widgets.Compare.CompareButton import CompareButton
from packages.Tabs.SubtitleTab.Widgets.Compare.CompareInternalTrackComboBox import (
    CompareInternalTrackComboBox,
)
from packages.Tabs.SubtitleTab.Widgets.Compare.FreeCompareButton import (
    FreeCompareButton,
)
from packages.Tabs.SubtitleTab.Widgets.Compare.replace_store import (
    clear_replace_for_tab,
    tab_used_comparator,
)
from packages.Tabs.SubtitleTab.Widgets.CrSubfix.CrSubfixButton import CrSubfixButton
from packages.Tabs.SubtitleTab.Widgets.MatchSubtitleLayout import MatchSubtitleLayout
from packages.Tabs.SubtitleTab.Widgets.SubtitleClearButton import SubtitleClearButton
from packages.Tabs.SubtitleTab.Widgets.SubtitleDelayDoubleSpinBox import (
    SubtitleDelayDoubleSpinBox,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleExtensionsCheckableComboBox import (
    SubtitleExtensionsCheckableComboBox,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleLanguageComboBox import (
    SubtitleLanguageComboBox,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleMuxOrderWidget import (
    SubtitleMuxOrderWidget,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleSetAsReferenceCheckBox import (
    SubtitleSetAsReferenceCheckBox,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleSetDefaultCheckBox import (
    SubtitleSetDefaultCheckBox,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleSetForcedCheckBox import (
    SubtitleSetForcedCheckBox,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleSourceButton import SubtitleSourceButton
from packages.Tabs.SubtitleTab.Widgets.SubtitleSourceLineEdit import (
    SubtitleSourceLineEdit,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleStartReviewButton import (
    SubtitleStartReviewButton,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleSyncToReferenceCheckBox import (
    SubtitleSyncToReferenceCheckBox,
)
from packages.Tabs.SubtitleTab.Widgets.SubtitleTrackNameComboBox import (
    SubtitleTrackNameComboBox,
)
from packages.Widgets.InvalidPathDialog import InvalidPathDialog
from packages.Widgets.RefreshFilesButton import RefreshFilesButton
from packages.Widgets.WarningDialog import WarningDialog


# noinspection PyAttributeOutsideInit
class SubtitleSelectionSetting(QGroupBox):
    tab_clicked_signal = Signal()
    reference_selected_signal = Signal(int)

    is_there_old_files_signal = Signal(bool)

    def __init__(self, tab_index):
        super().__init__()
        self.tab_index = tab_index
        self.create_properties()
        self.create_global_properties()
        self.create_widgets()
        self.setup_widgets()
        self.connect_signals()

    def create_widgets(self):
        self.subtitle_source_label = QLabel(tr("Subtitle Source Folder:"))
        self.subtitle_language_label = QLabel(tr("Language:"))
        self.subtitle_extension_label = QLabel(tr("Subtitle Extension:"))
        self.subtitle_delay_label = QLabel(tr("Delay:"))
        self.subtitle_sync_label = QLabel(tr("Start-Time Sync:"))
        self.subtitle_compare_label = QLabel(tr("Compare Against:"))
        self.subtitle_source_lineEdit = SubtitleSourceLineEdit()
        self.subtitle_source_button = SubtitleSourceButton()
        self.subtitle_clear_button = SubtitleClearButton()
        self.subtitle_refresh_files_button = RefreshFilesButton()
        self.subtitle_extensions_comboBox = SubtitleExtensionsCheckableComboBox()
        self.subtitle_language_comboBox = SubtitleLanguageComboBox(self.tab_index)
        self.subtitle_track_name_comboBox = SubtitleTrackNameComboBox(self.tab_index)
        self.subtitle_delay_spin = SubtitleDelayDoubleSpinBox(self.tab_index)
        self.subtitle_set_forced_checkBox = SubtitleSetForcedCheckBox(self.tab_index)
        self.subtitle_set_default_checkBox = SubtitleSetDefaultCheckBox(self.tab_index)
        self.subtitle_set_as_reference_checkBox = SubtitleSetAsReferenceCheckBox(
            self.tab_index
        )
        self.subtitle_sync_to_reference_checkBox = SubtitleSyncToReferenceCheckBox(
            self.tab_index
        )
        self.subtitle_start_review_button = SubtitleStartReviewButton(self.tab_index)
        self.subtitle_compare_track_comboBox = CompareInternalTrackComboBox(
            self.tab_index
        )
        self.subtitle_compare_button = CompareButton(self.tab_index, parent=self)
        self.subtitle_free_compare_button = FreeCompareButton(self.tab_index, parent=self)
        self.subtitle_crsubfix_button = CrSubfixButton(self.tab_index, parent=self)
        self.subtitle_compare_status_label = QLabel("")
        self.subtitle_mux_order_widget = SubtitleMuxOrderWidget(self.tab_index)
        self.subtitle_match_layout = MatchSubtitleLayout(
            parent=self, tab_index=self.tab_index
        )
        self.subtitle_options_layout = QHBoxLayout()
        self.subtitle_set_default_forced_layout = QHBoxLayout()
        self.subtitle_sync_layout = QHBoxLayout()
        self.subtitle_compare_layout = QHBoxLayout()
        # self.MainLayout = QVBoxLayout()
        self.main_layout = QGridLayout()
        self.setObjectName("main_groupBox")
        self.setStyleSheet(
            "QGroupBox#main_groupBox {subcontrol-origin: margin;left: 3px;padding: 3px 0px 3px 0px;}"
        )
        self.subtitle_match_groupBox = QGroupBox(tr("Subtitle Matching"))
        self.subtitle_match_groupBox.setLayout(self.subtitle_match_layout)

    def setup_widgets(self):
        self.setup_subtitle_main_groupBox()
        self.setup_layouts()

    # noinspection PyUnresolvedReferences
    def connect_signals(self):
        # self.subtitle_main_groupBox.toggled.connect(self.activate_tab)
        self.subtitle_source_button.clicked_signal.connect(self.update_folder_path)
        self.subtitle_source_lineEdit.edit_finished_signal.connect(
            self.update_folder_path
        )
        self.subtitle_refresh_files_button.clicked_signal.connect(self.update_folder_path)
        self.subtitle_source_lineEdit.set_is_drag_and_drop_signal.connect(
            self.update_is_drag_and_drop
        )
        self.subtitle_extensions_comboBox.close_list.connect(self.check_extension_changes)
        self.subtitle_match_layout.sync_subtitle_files_with_global_files_after_swap_delete_signal.connect(
            self.sync_subtitle_files_with_global_files
        )
        self.tab_clicked_signal.connect(self.tab_clicked)
        self.subtitle_set_as_reference_checkBox.reference_changed_signal.connect(
            self.reference_selected_signal.emit
        )
        self.subtitle_match_layout.subtitle_table.drop_folder_and_files_signal.connect(
            self.update_files_with_drag_and_drop
        )
        self.subtitle_clear_button.clear_files_signal.connect(self.clear_files)

    def create_global_properties(self):
        GlobalSetting.SUBTITLE_FILES_LIST[self.tab_index] = []
        GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST[self.tab_index] = []
        GlobalSetting.SUBTITLE_TRACK_NAME[self.tab_index] = ""
        GlobalSetting.SUBTITLE_DELAY[self.tab_index] = 0.0
        GlobalSetting.SUBTITLE_TAB_ENABLED[self.tab_index] = False
        GlobalSetting.SUBTITLE_SET_DEFAULT[self.tab_index] = False
        GlobalSetting.SUBTITLE_SET_FORCED[self.tab_index] = False
        GlobalSetting.SUBTITLE_SET_AS_REFERENCE[self.tab_index] = False
        GlobalSetting.SUBTITLE_SYNC_TO_REFERENCE[self.tab_index] = False
        GlobalSetting.SUBTITLE_SYNC_START_OVERRIDES[self.tab_index] = {}
        GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID[self.tab_index] = None
        GlobalSetting.SUBTITLE_COMPARE_INTERNAL_LABEL[self.tab_index] = ""
        clear_replace_for_tab(self.tab_index)
        GlobalSetting.SUBTITLE_SET_ORDER[self.tab_index] = -1
        GlobalSetting.SUBTITLE_LANGUAGE[self.tab_index] = (
            Options.CurrentPreset.Default_Subtitle_Language
        )

    def create_properties(self):
        self.folder_path = ""
        self.drag_and_dropped_text = tr("[Drag & Drop Files]")
        self.files_names_list = []
        self.files_names_absolute_list = []
        self.files_names_absolute_list_with_dropped_files = []
        self.current_subtitle_extensions = (
            Options.CurrentPreset.Default_Subtitle_Extensions
        )
        self.is_drag_and_drop = False

    def setup_layouts(self):
        self.setup_subtitle_check_default_forced_layout()
        self.setup_subtitle_options_layout()
        self.setup_subtitle_sync_layout()
        self.setup_subtitle_compare_layout()
        self.setup_main_layout()
        # self.setLayout(self.MainLayout)
        # self.MainLayout.addWidget(self.subtitle_tab_comboBox)
        # self.MainLayout.addWidget(self.subtitle_main_groupBox)

    def setup_subtitle_sync_layout(self):
        self.subtitle_sync_layout.addWidget(self.subtitle_set_as_reference_checkBox)
        self.subtitle_sync_layout.addWidget(self.subtitle_sync_to_reference_checkBox)
        self.subtitle_sync_layout.addWidget(self.subtitle_start_review_button)
        self.subtitle_sync_layout.addStretch()

    def setup_subtitle_compare_layout(self):
        self.subtitle_compare_layout.addWidget(self.subtitle_compare_track_comboBox)
        self.subtitle_compare_layout.addWidget(self.subtitle_compare_button)
        self.subtitle_compare_layout.addWidget(self.subtitle_free_compare_button)
        self.subtitle_compare_layout.addWidget(self.subtitle_crsubfix_button)
        self.subtitle_compare_layout.addWidget(self.subtitle_compare_status_label)
        self.subtitle_compare_layout.addStretch()

    def setup_subtitle_check_default_forced_layout(self):
        self.subtitle_set_default_forced_layout.addWidget(
            self.subtitle_set_default_checkBox, stretch=0
        )
        self.subtitle_set_default_forced_layout.addWidget(
            self.subtitle_set_forced_checkBox, stretch=0
        )
        self.subtitle_set_default_forced_layout.addWidget(
            self.subtitle_mux_order_widget, stretch=3
        )

    def setup_subtitle_options_layout(self):
        self.subtitle_options_layout.addWidget(self.subtitle_extensions_comboBox, 2)
        self.subtitle_options_layout.addWidget(self.subtitle_language_label)
        self.subtitle_options_layout.addWidget(self.subtitle_language_comboBox, 5)
        self.subtitle_options_layout.addWidget(self.subtitle_track_name_comboBox, 2)
        self.subtitle_options_layout.addWidget(self.subtitle_delay_label)
        self.subtitle_options_layout.addWidget(self.subtitle_delay_spin)
        self.subtitle_options_layout.addLayout(self.subtitle_set_default_forced_layout, 7)
        self.subtitle_options_layout.addStretch()

    def setup_main_layout(self):
        self.main_layout.addWidget(self.subtitle_source_label, 0, 0)
        self.main_layout.addWidget(self.subtitle_source_lineEdit, 0, 1, 1, 1)
        self.main_layout.addWidget(self.subtitle_clear_button, 0, 2, 1, 1)
        self.main_layout.addWidget(self.subtitle_refresh_files_button, 0, 3, 1, 1)
        self.main_layout.addWidget(self.subtitle_source_button, 0, 4)
        self.main_layout.addWidget(self.subtitle_sync_label, 1, 0)
        self.main_layout.addLayout(self.subtitle_sync_layout, 1, 1, 1, 4)
        self.main_layout.addWidget(self.subtitle_compare_label, 2, 0)
        self.main_layout.addLayout(self.subtitle_compare_layout, 2, 1, 1, 4)
        self.main_layout.addWidget(self.subtitle_extension_label, 3, 0)
        self.main_layout.addLayout(self.subtitle_options_layout, 3, 1, 1, 4)
        self.main_layout.addWidget(self.subtitle_match_groupBox, 4, 0, 1, -1)

    def setup_subtitle_main_groupBox(self):
        self.setLayout(self.main_layout)

    def update_folder_path(self, new_path: str):
        if new_path != "" and new_path != self.folder_path:
            FontAnalysis.clear_path_caches()
        if new_path != "":
            self.subtitle_source_lineEdit.set_text_safe_change(new_path)
            self.update_files_lists(new_path)
            self.show_subtitle_files_list()
            self.subtitle_refresh_files_button.update_current_path(new_path=new_path)
            self.subtitle_refresh_files_button.setEnabled(True)
        else:
            if self.is_drag_and_drop:
                self.subtitle_source_lineEdit.set_text_safe_change(
                    self.drag_and_dropped_text
                )

    def update_files_lists(self, folder_path):
        if folder_path == "" or folder_path.isspace():
            self.folder_path = ""
            if self.is_drag_and_drop:
                new_files_absolute_path_list = []
                self.files_names_list = []
                current_extensions = self.subtitle_extensions_comboBox.currentData()
                for (
                    file_absolute_path
                ) in self.files_names_absolute_list_with_dropped_files:
                    if os.path.isdir(file_absolute_path):
                        continue
                    if os.path.getsize(file_absolute_path) == 0:
                        continue
                    temp_file_name = os.path.basename(file_absolute_path)
                    for j in range(len(current_extensions)):
                        temp_file_extension_start_index = temp_file_name.rfind(".")
                        if temp_file_extension_start_index == -1:
                            continue
                        temp_file_extension = temp_file_name[
                            temp_file_extension_start_index + 1 :
                        ]
                        if temp_file_extension.lower() == current_extensions[j].lower():
                            new_files_absolute_path_list.append(file_absolute_path)
                            self.files_names_list.append(
                                os.path.basename(file_absolute_path)
                            )
                            break
                self.subtitle_source_lineEdit.stop_check_path = True
                self.subtitle_source_lineEdit.setText(self.drag_and_dropped_text)
                self.is_drag_and_drop = True
                self.folder_path = ""
                self.files_names_absolute_list = new_files_absolute_path_list.copy()
                self.files_names_absolute_list_with_dropped_files = (
                    new_files_absolute_path_list.copy()
                )
                self.subtitle_source_lineEdit.stop_check_path = False
            else:
                self.subtitle_source_lineEdit.set_text_safe_change("")
            return
        try:
            self.is_drag_and_drop = False
            self.folder_path = folder_path
            self.files_names_list = self.get_files_list(self.folder_path)
            self.files_names_absolute_list = get_files_names_absolute_list(
                self.files_names_list, self.folder_path
            )
            self.files_names_absolute_list_with_dropped_files = (
                self.files_names_absolute_list.copy()
            )
        except Exception:
            invalid_path_dialog = InvalidPathDialog(parent=self)
            invalid_path_dialog.execute()

    def check_extension_changes(self, new_extensions):
        if self.current_subtitle_extensions != new_extensions:
            self.current_subtitle_extensions = new_extensions
            self.update_files_lists(self.folder_path)
            self.show_subtitle_files_list()

    def get_files_list(self, folder_path):
        temp_files_names = sort_names_like_windows(names_list=os.listdir(folder_path))
        temp_files_names_absolute = get_files_names_absolute_list(
            temp_files_names, folder_path
        )
        current_extensions = self.subtitle_extensions_comboBox.currentData()
        result = []
        for i in range(len(temp_files_names)):
            if os.path.isdir(temp_files_names_absolute[i]):
                continue
            if os.path.getsize(temp_files_names_absolute[i]) == 0:
                continue
            for j in range(len(current_extensions)):
                temp_file_extension_start_index = str(temp_files_names[i]).rfind(".")
                if temp_file_extension_start_index == -1:
                    continue
                temp_file_extension = str(temp_files_names[i])[
                    temp_file_extension_start_index + 1 :
                ]
                if temp_file_extension.lower() == current_extensions[j].lower():
                    result.append(temp_files_names[i])
                    break
        return result

    def refresh_compare_marking(self) -> None:
        """Update the compare status label and repaint file marking.

        Called after comparator decisions change, on tab switch and
        whenever the tab files (and their decisions) are cleared.
        """
        try:
            marked = sum(
                1
                for entry in GlobalSetting.SUBTITLE_REPLACE_DECISIONS.values()
                if isinstance(entry, dict) and entry.get("tab") == self.tab_index
            )
        except (AttributeError, TypeError):
            marked = 0
        if marked:
            if GlobalSetting.JOB_QUEUE_EMPTY:
                suffix = tr(" · tab locked")
            else:
                suffix = tr(" · locked by the queue")
            if marked == 1:
                label = tr(
                    "Substitution prepared: {count} in this batch{suffix}",
                    count=marked,
                    suffix=suffix,
                )
            else:
                label = tr(
                    "Substitutions prepared: {count} in this batch{suffix}",
                    count=marked,
                    suffix=suffix,
                )
            self.subtitle_compare_status_label.setText(label)
        else:
            self.subtitle_compare_status_label.setText("")
        self.show_subtitle_files_list()

    def update_structure_lock(self) -> None:
        """Lock file-structure editing while this tab holds decisions.

        Same treatment as a built queue, except Compare stays enabled:
        unmarking in the dialog + Accept is the way back to editing.
        """
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            return  # queue lock rules apply
        if tab_used_comparator(self.tab_index):
            self.disable_editable_widgets()
            self.subtitle_compare_track_comboBox.setEnabled(True)
            self.subtitle_compare_button.setEnabled(True)
        else:
            self.enable_editable_widgets()

    def show_subtitle_files_list(self):
        self.update_other_classes_variables()
        self.subtitle_match_layout.show_subtitle_files()

    def update_other_classes_variables(self):
        # self.change_global_last_path_directory()
        self.change_global_subtitle_list()
        self.subtitle_source_button.set_is_there_old_file(len(self.files_names_list) > 0)
        self.subtitle_source_lineEdit.set_is_there_old_file(
            len(self.files_names_list) > 0
        )
        self.subtitle_extensions_comboBox.set_is_there_old_file(
            len(self.files_names_list) > 0
        )
        self.subtitle_clear_button.set_is_there_old_file(len(self.files_names_list) > 0)
        self.subtitle_source_lineEdit.set_current_folder_path(self.folder_path)
        self.subtitle_source_lineEdit.set_is_drag_and_drop(self.is_drag_and_drop)
        self.subtitle_extensions_comboBox.set_current_folder_path(self.folder_path)
        self.subtitle_extensions_comboBox.set_current_files_list(self.files_names_list)
        self.is_there_old_files_signal.emit(len(self.files_names_list) > 0)

    def clear_files(self):
        self.folder_path = ""
        self.files_names_list = []
        self.files_names_absolute_list = []
        self.files_names_absolute_list_with_dropped_files = []
        GlobalSetting.SUBTITLE_SYNC_START_OVERRIDES[self.tab_index] = {}
        GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID[self.tab_index] = None
        GlobalSetting.SUBTITLE_COMPARE_INTERNAL_LABEL[self.tab_index] = ""
        clear_replace_for_tab(self.tab_index)
        self.subtitle_compare_track_comboBox.set_tid(None)
        self.subtitle_refresh_files_button.update_current_path(new_path="")
        self.subtitle_refresh_files_button.setEnabled(True)
        self.subtitle_source_lineEdit.set_text_safe_change("")
        self.is_drag_and_drop = False
        self.refresh_compare_marking()
        self.update_structure_lock()

    def change_global_subtitle_list(self):
        GlobalSetting.SUBTITLE_TAB_ENABLED[self.tab_index] = (
            len(self.files_names_list) > 0
        )
        GlobalSetting.SUBTITLE_FILES_LIST[self.tab_index] = self.files_names_list
        GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST[self.tab_index] = (
            self.files_names_absolute_list
        )

    def show_video_files_list(self):
        self.subtitle_match_layout.show_video_files()

    def activate_tab(self, on):
        if on:
            self.show_video_files_list()
        else:
            self.subtitle_source_lineEdit.set_text_safe_change("")
            self.subtitle_match_layout.clear_tables()
            self.folder_path = ""
            self.files_names_list = []
            self.files_names_absolute_list = []
            self.current_subtitle_extensions = (
                Options.CurrentPreset.Default_Subtitle_Extensions
            )
            self.subtitle_extensions_comboBox.setData(self.current_subtitle_extensions)
            self.subtitle_track_name_comboBox.setEditText("")
            self.subtitle_set_forced_checkBox.setChecked(False)
            self.subtitle_set_default_checkBox.setChecked(False)
            self.subtitle_set_as_reference_checkBox.setChecked(False)
            self.subtitle_sync_to_reference_checkBox.setChecked(False)
            self.is_drag_and_drop = False
            self.subtitle_source_lineEdit.set_is_drag_and_drop(False)
            self.subtitle_delay_spin.setValue(0)
            GlobalSetting.SUBTITLE_FILES_LIST[self.tab_index] = []
            GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST[self.tab_index] = []
            GlobalSetting.SUBTITLE_TRACK_NAME[self.tab_index] = ""
            GlobalSetting.SUBTITLE_DELAY[self.tab_index] = 0.0
            GlobalSetting.SUBTITLE_SET_DEFAULT[self.tab_index] = False
            GlobalSetting.SUBTITLE_SET_FORCED[self.tab_index] = False
            GlobalSetting.SUBTITLE_SET_AS_REFERENCE[self.tab_index] = False
            GlobalSetting.SUBTITLE_SYNC_TO_REFERENCE[self.tab_index] = False
            GlobalSetting.SUBTITLE_SYNC_START_OVERRIDES[self.tab_index] = {}
            GlobalSetting.SUBTITLE_COMPARE_INTERNAL_TID[self.tab_index] = None
            GlobalSetting.SUBTITLE_COMPARE_INTERNAL_LABEL[self.tab_index] = ""
            clear_replace_for_tab(self.tab_index)
            self.subtitle_compare_track_comboBox.set_tid(None)
            GlobalSetting.SUBTITLE_SET_ORDER[self.tab_index] = -1
            GlobalSetting.SUBTITLE_TAB_ENABLED[self.tab_index] = False
            GlobalSetting.SUBTITLE_LANGUAGE[self.tab_index] = ""
            self.refresh_compare_marking()
            self.update_structure_lock()

    def mousePressEvent(self, Qmouseevent: QMouseEvent):
        if Qmouseevent.buttons() == Qt.MouseButton.RightButton:
            self.subtitle_match_layout.clear_subtitle_selection()
        if (
            Qmouseevent.buttons() == Qt.MouseButton.RightButton
            or Qmouseevent.buttons() == Qt.MouseButton.LeftButton
        ) and (self.subtitle_source_lineEdit.text() == ""):
            self.subtitle_source_lineEdit.set_text_safe_change(self.folder_path)
        return QWidget.mousePressEvent(self, Qmouseevent)

    def showEvent(self, a0: QShowEvent) -> None:
        super().showEvent(a0)
        self.show_video_files_list()

    def change_global_last_path_directory(self):
        if (
            self.folder_path != ""
            and not self.folder_path.isspace()
            and not self.is_drag_and_drop
        ):
            GlobalSetting.LAST_DIRECTORY_PATH = self.folder_path

    def tab_clicked(self):
        self.refresh_compare_marking()
        self.show_video_files_list()
        self.subtitle_track_name_comboBox.refresh_favorites()
        self.subtitle_compare_track_comboBox.refresh_tracks()
        self.update_sync_widgets_state()
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            self.update_subtitle_set_default_forced_state()
            self.disable_editable_widgets()
        else:
            self.enable_editable_widgets()
            self.check_if_video_modify_old_tracks_activated()
            self.update_subtitle_set_default_forced_state()
            self.update_sync_widgets_state()
            self.subtitle_mux_order_widget.check_current_status()
        self.update_structure_lock()

    def update_sync_widgets_state(self):
        self.subtitle_set_as_reference_checkBox.update_check_state()
        self.subtitle_sync_to_reference_checkBox.update_check_state()
        self.subtitle_start_review_button.update_check_state()
        can_sync = (
            len(GlobalSetting.SUBTITLE_FILES_LIST) >= 2 and GlobalSetting.JOB_QUEUE_EMPTY
        )
        self.subtitle_set_as_reference_checkBox.setEnabled(can_sync)
        self.subtitle_sync_to_reference_checkBox.setEnabled(can_sync)

    def check_if_video_modify_old_tracks_activated(self):
        if GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_REORDER_ACTIVATED:
            self.subtitle_mux_order_widget.setToolTip(
                tr(
                    "<nobr><b>[Semi Disabled]</b> Only [At Top] option is available<br>Because you have used <b>Modify Old "
                    "Tracks</b> option in Video Tab"
                )
            )

    def update_subtitle_set_default_forced_state(self):
        self.subtitle_set_default_checkBox.update_check_state()
        self.subtitle_set_forced_checkBox.update_check_state()

    def disable_editable_widgets(self):
        self.subtitle_source_lineEdit.setEnabled(False)
        self.subtitle_source_button.setEnabled(False)
        self.subtitle_extensions_comboBox.setEnabled(False)
        self.subtitle_language_comboBox.setEnabled(False)
        self.subtitle_track_name_comboBox.setEnabled(False)
        self.subtitle_delay_spin.setEnabled(False)
        self.subtitle_set_default_checkBox.setEnabled(False)
        self.subtitle_set_forced_checkBox.setEnabled(False)
        self.subtitle_set_as_reference_checkBox.setEnabled(False)
        self.subtitle_sync_to_reference_checkBox.setEnabled(False)
        self.subtitle_start_review_button.setEnabled(False)
        self.subtitle_compare_track_comboBox.setEnabled(False)
        self.subtitle_compare_button.setEnabled(False)
        # Free comparison is read-only: remain available when locked/queued.
        self.subtitle_free_compare_button.setEnabled(True)
        self.subtitle_crsubfix_button.setEnabled(True)
        self.setCheckable(False)
        self.subtitle_clear_button.setEnabled(False)
        self.subtitle_mux_order_widget.setEnabled(False)
        self.subtitle_refresh_files_button.setEnabled(False)
        self.subtitle_match_layout.disable_editable_widgets()

    def enable_editable_widgets(self):
        self.subtitle_source_lineEdit.setEnabled(True)
        self.subtitle_source_button.setEnabled(True)
        self.subtitle_extensions_comboBox.setEnabled(True)
        self.subtitle_language_comboBox.setEnabled(True)
        self.subtitle_track_name_comboBox.setEnabled(True)
        self.subtitle_delay_spin.setEnabled(True)
        self.subtitle_set_default_checkBox.setEnabled(True)
        self.subtitle_set_forced_checkBox.setEnabled(True)
        self.subtitle_compare_track_comboBox.setEnabled(True)
        self.subtitle_compare_button.setEnabled(True)
        self.subtitle_free_compare_button.setEnabled(True)
        self.subtitle_crsubfix_button.setEnabled(True)
        self.subtitle_clear_button.setEnabled(True)
        self.subtitle_mux_order_widget.setEnabled(True)
        if not self.is_drag_and_drop:
            self.subtitle_refresh_files_button.setEnabled(True)
        else:
            self.disable_subtitle_refresh_button_cause_drag_and_drop()
        self.subtitle_match_layout.enable_editable_widgets()
        self.update_sync_widgets_state()

    def sync_subtitle_files_with_global_files(self):
        self.files_names_list = GlobalSetting.SUBTITLE_FILES_LIST[self.tab_index]
        self.files_names_absolute_list = GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST[
            self.tab_index
        ]
        self.update_other_classes_variables()

    def update_files_with_drag_and_drop(self, paths_list):
        duplicate_flag = False
        not_duplicate_files_absolute_path_list = []
        not_duplicate_files_list = []
        duplicate_files_list = []
        new_files_absolute_path_list = []
        current_extensions = self.subtitle_extensions_comboBox.currentData()
        for path in paths_list:
            if os.path.isfile(path):
                if os.path.getsize(path) == 0:
                    continue
                temp_file_name = os.path.basename(path)
                for j in range(len(current_extensions)):
                    temp_file_extension_start_index = temp_file_name.rfind(".")
                    if temp_file_extension_start_index == -1:
                        continue
                    temp_file_extension = temp_file_name[
                        temp_file_extension_start_index + 1 :
                    ]
                    if temp_file_extension.lower() == current_extensions[j].lower():
                        new_files_absolute_path_list.append(path)
                        break
            else:
                new_files_absolute_path_list.extend(
                    sort_names_like_windows(
                        get_files_names_absolute_list(self.get_files_list(path), path)
                    )
                )

        for new_file_name in new_files_absolute_path_list:
            if os.path.basename(new_file_name).lower() in map(
                str.lower, self.files_names_list
            ):
                duplicate_flag = True
                duplicate_files_list.append(os.path.basename(new_file_name))
            else:
                not_duplicate_files_absolute_path_list.append(new_file_name)
                not_duplicate_files_list.append(os.path.basename(new_file_name))
                self.files_names_list.append(os.path.basename(new_file_name))
        self.subtitle_source_lineEdit.stop_check_path = True
        self.subtitle_source_lineEdit.setText(self.drag_and_dropped_text)
        self.is_drag_and_drop = True
        self.folder_path = ""
        self.files_names_absolute_list_with_dropped_files.extend(
            not_duplicate_files_absolute_path_list
        )
        self.files_names_absolute_list.extend(not_duplicate_files_absolute_path_list)
        self.show_subtitle_files_list()
        self.subtitle_source_lineEdit.stop_check_path = False
        if duplicate_flag:
            info_message = tr(
                "One or more files have the same name with the old files will be "
                "skipped:"
            )
            for file_name in duplicate_files_list:
                info_message += "\n" + file_name
            warning_dialog = WarningDialog(
                window_title=tr("Duplicate files names"),
                info_message=info_message,
                parent=self.window(),
            )
            warning_dialog.execute_wth_no_block()
        self.disable_subtitle_refresh_button_cause_drag_and_drop()

    def disable_subtitle_refresh_button_cause_drag_and_drop(self):
        self.subtitle_refresh_files_button.setEnabled(False)
        self.subtitle_refresh_files_button.setToolTip(
            tr("Disabled due to Drag/Drop mode")
        )

    def update_is_drag_and_drop(self, new_state):
        self.is_drag_and_drop = new_state

    def set_default_directory(self):
        self.subtitle_source_lineEdit.set_text_safe_change(
            Options.CurrentPreset.Default_Subtitle_Directory
        )
        self.update_folder_path(Options.CurrentPreset.Default_Subtitle_Directory)
        self.subtitle_source_lineEdit.check_new_path()

    def set_preset_options(self):
        self.create_properties()
        self.create_global_properties()
        self.subtitle_set_as_reference_checkBox.setChecked(False)
        self.subtitle_sync_to_reference_checkBox.setChecked(False)
        self.subtitle_language_comboBox.initialize()
        self.subtitle_language_comboBox.set_current_index()
        self.subtitle_extensions_comboBox.set_current_extensions()
        self.subtitle_compare_track_comboBox.refresh_tracks()
        self.set_default_directory()

    def update_theme_mode_state(self):
        if Options.Dark_Mode:
            self.setPalette(get_dark_palette())
        else:
            self.setPalette(get_light_palette())
        self.setStyleSheet(
            "QGroupBox#main_groupBox {subcontrol-origin: margin;left: 3px;padding: 3px 0px 3px 0px;}"
        )
