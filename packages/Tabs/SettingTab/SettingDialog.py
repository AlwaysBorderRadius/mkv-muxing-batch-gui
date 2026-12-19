# import faulthandler
from PySide6 import QtGui
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from packages.Startup.GlobalFiles import InfoIconPath
from packages.Startup.GlobalIcons import SettingIcon
from packages.Startup.I18n import tr
from packages.Startup.InitializeScreenResolution import screen_size
from packages.Startup.Options import (
    DEFAULT_SUBTITLE_KARAOKE_EFFECT_KEYWORDS,
    DEFAULT_SUBTITLE_KARAOKE_STYLE_KEYWORDS,
    Options,
    get_names_list_of_presets,
    parse_keywords_text,
    save_options,
)
from packages.Startup.SubtitleStartTimeSync import invalidate_subtitle_cue_cache
from packages.Tabs.SettingTab.Widgets.AboutButton import AboutButton
from packages.Tabs.SettingTab.Widgets.PresetTabComboBox import PresetTabComboBox
from packages.Tabs.SettingTab.Widgets.PresetTabDeleteButton import PresetTabDeleteButton
from packages.Tabs.SettingTab.Widgets.PresetTabRenameButton import PresetTabRenameButton
from packages.Tabs.SettingTab.Widgets.PresetTabSetDeafultButton import (
    PresetTabSetDefaultButton,
)
from packages.Tabs.SettingTab.Widgets.PresetTabWidget import PresetTabWidget
from packages.Tabs.SettingTab.Widgets.TrackNamePreferenceDialog import (
    TrackNamePreferenceDialog,
)
from packages.Widgets.MyDialog import MyDialog
from packages.Widgets.SingleDefaultPresetsData import SingleDefaultPresetsData

# faulthandler.enable()


class SettingDialog(MyDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowIcon(SettingIcon)
        self.setWindowTitle(tr("Options"))
        self.setMinimumWidth(screen_size.width() // 1.9)
        self.message = QLabel()
        self.extra_message = QLabel()
        self.yes_button = QPushButton(tr("OK"))
        self.no_button = QPushButton(tr("Cancel"))
        self.setting_info_text_icon_label = QLabel()
        self.setting_info_text_icon_pixmap = QPixmap(InfoIconPath)
        self.setting_info_text_icon_label.setPixmap(self.setting_info_text_icon_pixmap)
        self.setting_info_text_label = QLabel(
            tr("Changes will take effect on next launch")
        )
        self.setting_about_button = AboutButton()

        self.preset_tabs = []
        self.preset_counter = 0
        self.preset_tab_label = QLabel(tr("Presets: "))
        self.preset_tab_comboBox = PresetTabComboBox(
            items=get_names_list_of_presets(),
            activated_preset_id=Options.FavoritePresetId,
        )
        self.preset_tab_delete_button = PresetTabDeleteButton()
        self.preset_tab_rename_button = PresetTabRenameButton()
        self.preset_tab_set_default_button = PresetTabSetDefaultButton()
        self.preset_tab_ask_on_start_check_box = QCheckBox(
            tr("Ask for preset on startup")
        )
        self.karaoke_settings_groupBox = QGroupBox(tr("Subtitle Start-Time Detection"))
        self.karaoke_tag_filter_check_box = QCheckBox(
            tr("Detect karaoke lines by {\\k...} override tags")
        )
        self.karaoke_style_keywords_label = QLabel(
            tr("Style keywords (comma separated):")
        )
        self.karaoke_style_keywords_lineEdit = QLineEdit()
        self.karaoke_style_keywords_lineEdit.setToolTip(
            tr(
                "Lines whose style contains one of these keywords are treated as karaoke.\n"
                "Defaults: "
            )
            + ", ".join(DEFAULT_SUBTITLE_KARAOKE_STYLE_KEYWORDS)
            + tr("\n\nEmpty list = style filter disabled")
        )
        self.karaoke_style_keywords_reset_button = QPushButton(tr("Reset"))
        self.karaoke_style_keywords_reset_button.setToolTip(
            tr("Restore default style keywords")
        )
        self.karaoke_effect_keywords_label = QLabel(
            tr("Effect keywords (comma separated):")
        )
        self.karaoke_effect_keywords_lineEdit = QLineEdit()
        self.karaoke_effect_keywords_lineEdit.setToolTip(
            tr(
                "Lines whose effect contains one of these keywords are treated as karaoke.\n"
                "Defaults: "
            )
            + ", ".join(DEFAULT_SUBTITLE_KARAOKE_EFFECT_KEYWORDS)
            + tr("\n\nEmpty list = effect filter disabled")
        )
        self.karaoke_effect_keywords_reset_button = QPushButton(tr("Reset"))
        self.karaoke_effect_keywords_reset_button.setToolTip(
            tr("Restore default effect keywords")
        )

        self.karaoke_style_keywords_lineEdit.setText(
            ", ".join(Options.Subtitle_Karaoke_Style_Keywords)
        )
        self.karaoke_effect_keywords_lineEdit.setText(
            ", ".join(Options.Subtitle_Karaoke_Effect_Keywords)
        )
        self.karaoke_tag_filter_check_box.setChecked(Options.Subtitle_Karaoke_Tag_Filter)
        self.window_groupBox = QGroupBox(tr("Main Window"))
        self.remember_window_placement_check_box = QCheckBox(
            tr("Remember window size and position")
        )
        self.remember_window_placement_check_box.setToolTip(
            tr(
                "Save the main window size, position and maximized state on exit "
                "and restore them on next launch."
            )
        )
        self.remember_window_placement_check_box.setChecked(
            Options.Remember_Window_Placement
        )
        self.language_label = QLabel(tr("Language:"))
        self.language_comboBox = QComboBox()
        self.language_comboBox.addItem("English", "en")
        self.language_comboBox.addItem("Español", "es")
        language_index = self.language_comboBox.findData(Options.Interface_Language)
        self.language_comboBox.setCurrentIndex(max(language_index, 0))
        self.language_comboBox.setToolTip(
            tr("Interface language. The change takes effect on next launch.")
        )
        self.track_names_groupBox = QGroupBox(tr("Favorite Subtitle Track Names"))
        self.track_names_label = QLabel(tr("Favorite Subtitle Track Names:"))
        self.track_names_preview_lineEdit = QLineEdit()
        self.track_names_preview_lineEdit.setReadOnly(True)
        self.track_names_manage_button = QPushButton()
        self.track_names_manage_button.setIcon(SettingIcon)
        self.track_names_manage_button.setText(tr("Manage..."))
        self.track_names_manage_button.setToolTip(
            tr(
                "Manage the subtitle track names shown in the Subtitle tab Track Name dropdown"
            )
        )
        self.audio_track_names_groupBox = QGroupBox(tr("Favorite Audio Track Names"))
        self.audio_track_names_label = QLabel(tr("Favorite Audio Track Names:"))
        self.audio_track_names_preview_lineEdit = QLineEdit()
        self.audio_track_names_preview_lineEdit.setReadOnly(True)
        self.audio_track_names_manage_button = QPushButton()
        self.audio_track_names_manage_button.setIcon(SettingIcon)
        self.audio_track_names_manage_button.setText(tr("Manage..."))
        self.audio_track_names_manage_button.setToolTip(
            tr("Manage the audio track names shown in the Audio tab Track Name dropdown")
        )
        self.video_track_names_groupBox = QGroupBox(tr("Favorite Video Track Names"))
        self.video_track_names_label = QLabel(tr("Favorite Video Track Names:"))
        self.video_track_names_preview_lineEdit = QLineEdit()
        self.video_track_names_preview_lineEdit.setReadOnly(True)
        self.video_track_names_manage_button = QPushButton()
        self.video_track_names_manage_button.setIcon(SettingIcon)
        self.video_track_names_manage_button.setText(tr("Manage..."))
        self.video_track_names_manage_button.setToolTip(
            tr(
                "Manage the video track names shown in the Modify Old Tracks "
                "Track Name dropdown"
            )
        )
        self.update_track_names_preview()
        self.preset_tab_setting_layout = QHBoxLayout()
        self.current_tab_index = 0
        self.current_preset_tab = None
        self.setup_presets()
        self.preset_tab_setting_layout.addWidget(self.preset_tab_label)
        self.preset_tab_setting_layout.addWidget(self.preset_tab_comboBox)
        self.preset_tab_setting_layout.addWidget(self.preset_tab_rename_button)
        self.preset_tab_setting_layout.addWidget(self.preset_tab_delete_button)
        self.preset_tab_setting_layout.addWidget(self.preset_tab_set_default_button)
        self.preset_tab_setting_layout.addStretch(200)
        self.preset_tab_setting_layout.addWidget(self.preset_tab_ask_on_start_check_box)
        self.preset_tab_setting_layout.setContentsMargins(0, 0, 0, 0)
        self.buttons_layout = QHBoxLayout()
        self.buttons_layout.addStretch(stretch=3)
        self.buttons_layout.addWidget(self.yes_button, stretch=2)
        self.buttons_layout.addWidget(self.no_button, stretch=2)
        self.buttons_layout.addStretch(stretch=3)

        self.setting_info_layout = QHBoxLayout()
        self.setting_info_layout.addWidget(self.setting_info_text_icon_label, stretch=0)
        self.setting_info_layout.addWidget(self.setting_info_text_label, stretch=1)
        self.setting_info_layout.addWidget(
            self.setting_about_button, stretch=0, alignment=Qt.AlignmentFlag.AlignRight
        )

        self.karaoke_settings_layout = QGridLayout()
        self.karaoke_settings_layout.addWidget(
            self.karaoke_tag_filter_check_box, 0, 0, 1, 3
        )
        self.karaoke_settings_layout.addWidget(self.karaoke_style_keywords_label, 1, 0)
        self.karaoke_settings_layout.addWidget(self.karaoke_style_keywords_lineEdit, 1, 1)
        self.karaoke_settings_layout.addWidget(
            self.karaoke_style_keywords_reset_button, 1, 2
        )
        self.karaoke_settings_layout.addWidget(self.karaoke_effect_keywords_label, 2, 0)
        self.karaoke_settings_layout.addWidget(
            self.karaoke_effect_keywords_lineEdit, 2, 1
        )
        self.karaoke_settings_layout.addWidget(
            self.karaoke_effect_keywords_reset_button, 2, 2
        )
        self.karaoke_settings_layout.setColumnStretch(0, 0)
        self.karaoke_settings_layout.setColumnStretch(1, 1)
        self.karaoke_settings_layout.setColumnStretch(2, 0)
        self.karaoke_settings_layout.setContentsMargins(5, 5, 5, 5)
        self.karaoke_settings_groupBox.setLayout(self.karaoke_settings_layout)

        self.track_names_layout = QHBoxLayout()
        self.track_names_layout.addWidget(self.track_names_label, stretch=0)
        self.track_names_layout.addWidget(self.track_names_preview_lineEdit, stretch=1)
        self.track_names_layout.addWidget(self.track_names_manage_button, stretch=0)
        self.track_names_layout.setContentsMargins(5, 5, 5, 5)
        self.track_names_groupBox.setLayout(self.track_names_layout)

        self.audio_track_names_layout = QHBoxLayout()
        self.audio_track_names_layout.addWidget(self.audio_track_names_label, stretch=0)
        self.audio_track_names_layout.addWidget(
            self.audio_track_names_preview_lineEdit, stretch=1
        )
        self.audio_track_names_layout.addWidget(
            self.audio_track_names_manage_button, stretch=0
        )
        self.audio_track_names_layout.setContentsMargins(5, 5, 5, 5)
        self.audio_track_names_groupBox.setLayout(self.audio_track_names_layout)

        self.video_track_names_layout = QHBoxLayout()
        self.video_track_names_layout.addWidget(self.video_track_names_label, stretch=0)
        self.video_track_names_layout.addWidget(
            self.video_track_names_preview_lineEdit, stretch=1
        )
        self.video_track_names_layout.addWidget(
            self.video_track_names_manage_button, stretch=0
        )
        self.video_track_names_layout.setContentsMargins(5, 5, 5, 5)
        self.video_track_names_groupBox.setLayout(self.video_track_names_layout)

        self.window_layout = QHBoxLayout()
        self.window_layout.addWidget(self.remember_window_placement_check_box)
        self.window_layout.addStretch(1)
        self.window_layout.addWidget(self.language_label)
        self.window_layout.addWidget(self.language_comboBox)
        self.window_layout.setContentsMargins(5, 5, 5, 5)
        self.window_groupBox.setLayout(self.window_layout)

        self.update_groupBox = QGroupBox(tr("Updates"))
        self.update_notify_check_box = QCheckBox(
            tr("Notify me of new versions on startup")
        )
        self.update_notify_check_box.setToolTip(
            tr("Check fork releases on startup via GitHub API")
        )
        self.update_auto_check_box = QCheckBox(
            tr("Check automatically (otherwise only with the button)")
        )
        self.update_auto_check_box.setToolTip(
            tr("When off, no background check runs. Manual check is in About")
        )
        self.update_tools_check_box = QCheckBox(tr("Include MKVToolNix"))
        self.update_tools_check_box.setToolTip(
            tr("Check the MKVToolNix version in use against mkvtoolnix.download")
        )
        self.update_skipped_label = QLabel("")
        self.update_clear_skipped_button = QPushButton(tr("Clear"))
        self.update_clear_skipped_button.setToolTip(
            tr("Forget the skipped version and notify again")
        )
        self.update_skipped_row = QHBoxLayout()
        self.update_skipped_row.addWidget(self.update_skipped_label, stretch=1)
        self.update_skipped_row.addWidget(self.update_clear_skipped_button)
        self.update_tools_skipped_label = QLabel("")
        self.update_clear_tools_skipped_button = QPushButton(tr("Clear"))
        self.update_clear_tools_skipped_button.setToolTip(
            tr("Forget the skipped MKVToolNix version and notify again")
        )
        self.update_tools_skipped_row = QHBoxLayout()
        self.update_tools_skipped_row.addWidget(
            self.update_tools_skipped_label, stretch=1
        )
        self.update_tools_skipped_row.addWidget(self.update_clear_tools_skipped_button)
        self.update_layout = QVBoxLayout()
        self.update_layout.addWidget(self.update_notify_check_box)
        self.update_layout.addWidget(self.update_auto_check_box)
        self.update_layout.addWidget(self.update_tools_check_box)
        self.update_layout.addLayout(self.update_skipped_row)
        self.update_layout.addLayout(self.update_tools_skipped_row)
        self.update_layout.setContentsMargins(5, 5, 5, 5)
        self.update_groupBox.setLayout(self.update_layout)
        self.update_notify_check_box.setChecked(Options.Update_Check_Enabled)
        self.update_auto_check_box.setChecked(Options.Update_Check_Auto)
        self.update_tools_check_box.setChecked(Options.Update_Check_Tools_Enabled)
        self.refresh_update_skipped_label()
        self.refresh_tools_skipped_label()

        self.caches_groupBox = QGroupBox(tr("Caches (cleaned on startup)"))
        self.compare_cache_age_spin = QSpinBox()
        self.compare_cache_age_spin.setRange(1, 365)
        self.compare_cache_age_spin.setValue(Options.Compare_Cache_Max_Age_Days)
        self.compare_cache_age_spin.setToolTip(
            tr("Delete comparator extractions older than this (days)")
        )
        self.compare_cache_clear_button = QPushButton(tr("Clear now"))
        self.compare_cache_info_label = QLabel("")
        self.font_cache_age_spin = QSpinBox()
        self.font_cache_age_spin.setRange(1, 90)
        self.font_cache_age_spin.setValue(Options.Font_Cache_Max_Age_Days)
        self.font_cache_age_spin.setToolTip(
            tr("Delete font-analysis caches older than this (days)")
        )
        self.font_cache_clear_button = QPushButton(tr("Clear now"))
        self.font_cache_info_label = QLabel("")
        self.crsubfix_history_age_spin = QSpinBox()
        self.crsubfix_history_age_spin.setRange(1, 365)
        self.crsubfix_history_age_spin.setValue(
            Options.CrSubfix_History_Max_Age_Days
        )
        self.crsubfix_history_age_spin.setToolTip(
            tr("Delete cr-subfix correction history older than this (days)")
        )
        self.crsubfix_history_clear_button = QPushButton(tr("Clear all"))
        self.crsubfix_history_info_label = QLabel("")
        self.caches_layout = QGridLayout()
        self.caches_layout.addWidget(
            QLabel(tr("Comparator cache: older than (days)")), 0, 0
        )
        self.caches_layout.addWidget(self.compare_cache_age_spin, 0, 1)
        self.caches_layout.addWidget(self.compare_cache_info_label, 0, 2)
        self.caches_layout.addWidget(self.compare_cache_clear_button, 0, 3)
        self.caches_layout.addWidget(QLabel(tr("Font cache: older than (days)")), 1, 0)
        self.caches_layout.addWidget(self.font_cache_age_spin, 1, 1)
        self.caches_layout.addWidget(self.font_cache_info_label, 1, 2)
        self.caches_layout.addWidget(self.font_cache_clear_button, 1, 3)
        self.caches_layout.addWidget(
            QLabel(tr("Cr-subfix history: older than (days)")), 2, 0
        )
        self.caches_layout.addWidget(self.crsubfix_history_age_spin, 2, 1)
        self.caches_layout.addWidget(self.crsubfix_history_info_label, 2, 2)
        self.caches_layout.addWidget(self.crsubfix_history_clear_button, 2, 3)
        self.caches_layout.setColumnStretch(2, 1)
        self.caches_layout.setContentsMargins(5, 5, 5, 5)
        self.caches_groupBox.setLayout(self.caches_layout)
        self.refresh_cache_labels()

        self.main_layout = QGridLayout()
        self.options_tabs = QTabWidget()
        self.presets_page = QWidget()
        self.general_page = QWidget()
        self.track_names_page = QWidget()
        self.presets_page_layout = QVBoxLayout()
        self.preset_editor_layout = QVBoxLayout()
        self.preset_editor_container = QWidget()
        self.preset_editor_container.setLayout(self.preset_editor_layout)
        self.presets_page_layout.addLayout(self.preset_tab_setting_layout)
        self.presets_page_layout.addWidget(self.preset_editor_container)
        self.presets_page.setLayout(self.presets_page_layout)
        self.general_page_layout = QVBoxLayout()
        self.general_page_layout.addWidget(self.karaoke_settings_groupBox)
        self.general_page_layout.addWidget(self.window_groupBox)
        self.general_page_layout.addWidget(self.update_groupBox)
        self.general_page_layout.addWidget(self.caches_groupBox)
        self.general_page_layout.addStretch(stretch=1)
        self.general_page.setLayout(self.general_page_layout)
        self.track_names_page_layout = QVBoxLayout()
        self.track_names_page_layout.addWidget(self.track_names_groupBox)
        self.track_names_page_layout.addWidget(self.audio_track_names_groupBox)
        self.track_names_page_layout.addWidget(self.video_track_names_groupBox)
        self.track_names_page_layout.addStretch(stretch=1)
        self.track_names_page.setLayout(self.track_names_page_layout)
        self.options_tabs.addTab(self.presets_page, tr("Presets"))
        self.options_tabs.addTab(self.general_page, tr("General"))
        self.options_tabs.addTab(self.track_names_page, tr("Track Names"))
        self.main_layout.addWidget(self.options_tabs, 0, 0, 1, 1)
        self.preset_editor_layout.addWidget(self.current_preset_tab)
        self.main_layout.addLayout(self.setting_info_layout, 1, 0, 1, 1)
        self.main_layout.addLayout(self.buttons_layout, 2, 0, 1, 1)

        self.main_layout.setRowStretch(0, 1)
        self.main_layout.setRowStretch(1, 0)
        self.main_layout.setRowStretch(2, 0)
        self.main_layout.setContentsMargins(10, 10, 10, 10)
        self.setLayout(self.main_layout)

        self.result = "No"
        self.setup_ui()
        self.signal_connect()

    def setup_presets(self):
        self.preset_tab_comboBox.setCurrentIndex(Options.FavoritePresetId)
        self.preset_tab_comboBox.updateText(self.preset_tab_comboBox.currentText())
        for preset_id in range(len(Options.DefaultPresets)):
            self.preset_tabs.append(PresetTabWidget(Options.DefaultPresets[preset_id]))
            self.preset_counter += 1
        self.current_tab_index = Options.FavoritePresetId
        self.current_preset_tab = self.preset_tabs[self.current_tab_index]
        self.preset_tab_ask_on_start_check_box.setChecked(
            Options.Choose_Preset_On_Startup
        )
        self.update_rename_button_current_tab_name()

    def setup_ui(self):
        self.disable_question_mark_window()

    def signal_connect(self):
        self.yes_button.clicked.connect(self.click_yes)
        self.no_button.clicked.connect(self.click_no)
        self.preset_tab_comboBox.current_tab_changed_signal.connect(
            self.change_current_preset_tab
        )
        self.preset_tab_comboBox.create_new_tab_signal.connect(self.create_new_preset_tab)
        self.preset_tab_delete_button.remove_tab_signal.connect(self.delete_current_tab)
        self.preset_tab_rename_button.rename_tab_signal.connect(
            self.update_current_preset_name
        )
        self.preset_tab_set_default_button.set_active_preset_signal.connect(
            self.update_default_preset
        )
        self.karaoke_style_keywords_reset_button.clicked.connect(
            self.reset_karaoke_style_keywords
        )
        self.karaoke_effect_keywords_reset_button.clicked.connect(
            self.reset_karaoke_effect_keywords
        )
        self.track_names_manage_button.clicked.connect(
            self.manage_track_names_button_clicked
        )
        self.audio_track_names_manage_button.clicked.connect(
            self.manage_audio_track_names_button_clicked
        )
        self.video_track_names_manage_button.clicked.connect(
            self.manage_video_track_names_button_clicked
        )
        self.update_clear_skipped_button.clicked.connect(self.clear_skipped_version)
        self.update_clear_tools_skipped_button.clicked.connect(
            self.clear_tools_skipped_version
        )
        self.compare_cache_clear_button.clicked.connect(self.clear_compare_cache_now)
        self.font_cache_clear_button.clicked.connect(self.clear_font_cache_now)
        self.crsubfix_history_clear_button.clicked.connect(
            self.clear_crsubfix_history_now
        )

    def update_track_names_preview(self):
        self.track_names_preview_lineEdit.setText(
            ", ".join(Options.Subtitle_Favorite_Track_Names)
        )
        self.audio_track_names_preview_lineEdit.setText(
            ", ".join(Options.Audio_Favorite_Track_Names)
        )
        self.video_track_names_preview_lineEdit.setText(
            ", ".join(Options.Video_Favorite_Track_Names)
        )

    def manage_track_names_button_clicked(self):
        track_names_preference_dialog = TrackNamePreferenceDialog(
            old_favorite=Options.Subtitle_Favorite_Track_Names,
            parent=self,
        )
        track_names_preference_dialog.execute()
        Options.Subtitle_Favorite_Track_Names = (
            track_names_preference_dialog.current_favorite.copy()
        )
        self.update_track_names_preview()

    def manage_audio_track_names_button_clicked(self):
        track_names_preference_dialog = TrackNamePreferenceDialog(
            old_favorite=Options.Audio_Favorite_Track_Names,
            parent=self,
            title="Audio Track Names Preference",
            label="Favorite Audio Track Names:",
        )
        track_names_preference_dialog.execute()
        Options.Audio_Favorite_Track_Names = (
            track_names_preference_dialog.current_favorite.copy()
        )
        self.update_track_names_preview()

    def manage_video_track_names_button_clicked(self):
        track_names_preference_dialog = TrackNamePreferenceDialog(
            old_favorite=Options.Video_Favorite_Track_Names,
            parent=self,
            title="Video Track Names Preference",
            label="Favorite Video Track Names:",
        )
        track_names_preference_dialog.execute()
        Options.Video_Favorite_Track_Names = (
            track_names_preference_dialog.current_favorite.copy()
        )
        self.update_track_names_preview()

    def refresh_update_skipped_label(self) -> None:
        skipped = (Options.Update_Skipped_Version or "").strip()
        if skipped:
            self.update_skipped_label.setText(
                tr("Skipped version: {version}", version=skipped)
            )
        else:
            self.update_skipped_label.setText(tr("Skipped version: none"))

    def refresh_tools_skipped_label(self) -> None:
        skipped = (Options.Update_Tools_Skipped_Version or "").strip()
        if skipped:
            self.update_tools_skipped_label.setText(
                tr("Skipped tools: {version}", version=skipped)
            )
        else:
            self.update_tools_skipped_label.setText(tr("Skipped tools: none"))

    def clear_skipped_version(self) -> None:
        Options.Update_Skipped_Version = ""
        self.refresh_update_skipped_label()

    def clear_tools_skipped_version(self) -> None:
        Options.Update_Tools_Skipped_Version = ""
        self.refresh_tools_skipped_label()

    def refresh_cache_labels(self) -> None:
        try:
            from packages.Tabs.SubtitleTab.Widgets.Compare.session_builder import (
                compare_cache_dir,
            )

            n, size = self._folder_usage(compare_cache_dir())
            self.compare_cache_info_label.setText(
                tr(
                    "Comparator cache: {count} files ({size:.1f} MB)",
                    count=n,
                    size=size / 1048576,
                )
            )
        except Exception:
            self.compare_cache_info_label.setText(tr("Comparator cache: unknown"))
        try:
            n, size = self._folders_usage(self._font_cache_folders())
            self.font_cache_info_label.setText(
                tr(
                    "Font cache: {count} files ({size:.1f} MB)",
                    count=n,
                    size=size / 1048576,
                )
            )
        except Exception:
            self.font_cache_info_label.setText(tr("Font cache: unknown"))
        try:
            from packages.Tabs.SubtitleTab.Widgets.CrSubfix.history import (
                history_stats,
            )

            count, size = history_stats()
            self.crsubfix_history_info_label.setText(
                tr(
                    "Cr-subfix history: {count} variants ({size:.1f} MB)",
                    count=count,
                    size=size / 1048576,
                )
            )
        except Exception:
            self.crsubfix_history_info_label.setText(
                tr("Cr-subfix history: unknown")
            )

    @staticmethod
    def _font_cache_folders():
        from packages.Startup.GlobalFiles import (
            EmbeddedExtractedFolderPath,
            TrimmedFontsFolderPath,
        )

        return (TrimmedFontsFolderPath, EmbeddedExtractedFolderPath)

    @staticmethod
    def _folder_usage(folder) -> tuple[int, int]:
        """Count files and bytes under folder (any depth)."""
        from pathlib import Path

        root = Path(folder)
        if not root.is_dir():
            return 0, 0
        n, size = 0, 0
        for f in root.rglob("*"):
            try:
                if f.is_file():
                    n += 1
                    size += f.stat().st_size
            except OSError:
                pass
        return n, size

    @staticmethod
    def _folders_usage(folders) -> tuple[int, int]:
        n, size = 0, 0
        for folder in folders:
            count, total = SettingDialog._folder_usage(folder)
            n += count
            size += total
        return n, size

    def clear_compare_cache_now(self) -> None:
        try:
            from packages.Tabs.SubtitleTab.Widgets.Compare.session_builder import (
                cleanup_compare_cache,
            )

            n, mb = cleanup_compare_cache(int(self.compare_cache_age_spin.value()))
            self.refresh_cache_labels()
            self.compare_cache_info_label.setText(
                tr(
                    "Comparator cache: cleared {count} files ({size:.1f} MB)",
                    count=n,
                    size=mb,
                )
            )
        except Exception as e:
            self.compare_cache_info_label.setText(tr("Clear failed: {error}", error=e))

    def clear_font_cache_now(self) -> None:
        try:
            from packages.Tabs.AttachmentTab.FontAnalysis import (
                cleanup_old_font_caches,
            )

            before_n, before_size = self._folders_usage(self._font_cache_folders())
            cleanup_old_font_caches(int(self.font_cache_age_spin.value()))
            after_n, after_size = self._folders_usage(self._font_cache_folders())
            self.refresh_cache_labels()
            self.font_cache_info_label.setText(
                tr(
                    "Font cache: cleared {count} files ({size:.1f} MB)",
                    count=before_n - after_n,
                    size=(before_size - after_size) / 1048576,
                )
            )
        except Exception as e:
            self.font_cache_info_label.setText(tr("Clear failed: {error}", error=e))

    def clear_crsubfix_history_now(self) -> None:
        try:
            from packages.Tabs.SubtitleTab.Widgets.CrSubfix.history import (
                clear_history,
            )

            stats = clear_history()
            self.refresh_cache_labels()
            self.crsubfix_history_info_label.setText(
                tr(
                    "Cr-subfix history: cleared {count} variants ({size:.1f} MB)",
                    count=int(stats.get("variants_removed") or 0),
                    size=float(stats.get("freed_bytes") or 0) / 1048576,
                )
            )
        except Exception as e:
            self.crsubfix_history_info_label.setText(
                tr("Clear failed: {error}", error=e)
            )

    def reset_karaoke_style_keywords(self):
        self.karaoke_style_keywords_lineEdit.setText(
            ", ".join(DEFAULT_SUBTITLE_KARAOKE_STYLE_KEYWORDS)
        )

    def reset_karaoke_effect_keywords(self):
        self.karaoke_effect_keywords_lineEdit.setText(
            ", ".join(DEFAULT_SUBTITLE_KARAOKE_EFFECT_KEYWORDS)
        )

    def click_yes(self):
        self.result = "Yes"
        self.save_new_settings()
        self.close()

    def click_no(self):
        self.result = "No"
        self.close()

    def save_new_settings(self):
        default_options = []
        for preset_id in range(self.preset_counter):
            temp_default_options = self.preset_tabs[
                preset_id
            ].get_current_options_as_option_data()
            temp_default_options.Preset_Name = self.preset_tab_comboBox.itemText(
                preset_id
            )
            default_options.append(temp_default_options)
        Options.DefaultPresets = default_options.copy()
        Options.Choose_Preset_On_Startup = (
            self.preset_tab_ask_on_start_check_box.isChecked()
        )
        Options.Subtitle_Karaoke_Tag_Filter = (
            self.karaoke_tag_filter_check_box.isChecked()
        )
        Options.Subtitle_Karaoke_Style_Keywords = parse_keywords_text(
            self.karaoke_style_keywords_lineEdit.text()
        )
        Options.Subtitle_Karaoke_Effect_Keywords = parse_keywords_text(
            self.karaoke_effect_keywords_lineEdit.text()
        )
        Options.Remember_Window_Placement = (
            self.remember_window_placement_check_box.isChecked()
        )
        language = self.language_comboBox.currentData()
        Options.Interface_Language = language if language in ("en", "es") else "en"
        Options.Update_Check_Enabled = self.update_notify_check_box.isChecked()
        Options.Update_Check_Auto = self.update_auto_check_box.isChecked()
        Options.Update_Check_Tools_Enabled = self.update_tools_check_box.isChecked()
        Options.Compare_Cache_Max_Age_Days = int(self.compare_cache_age_spin.value())
        Options.Font_Cache_Max_Age_Days = int(self.font_cache_age_spin.value())
        Options.CrSubfix_History_Max_Age_Days = max(
            1, min(365, int(self.crsubfix_history_age_spin.value()))
        )
        Options.FavoritePresetId = self.preset_tab_comboBox.activated_preset_id
        save_options()
        invalidate_subtitle_cue_cache()

    def change_current_preset_tab(self, tab_index):
        self.preset_editor_layout.replaceWidget(
            self.current_preset_tab, self.preset_tabs[tab_index]
        )
        self.current_preset_tab.hide()
        self.preset_tabs[tab_index].show()
        self.current_preset_tab = self.preset_tabs[tab_index]
        # if tab_index == 0:
        #     self.preset_tab_delete_button.hide()
        # else:
        #     self.preset_tab_delete_button.show()
        self.current_tab_index = tab_index
        self.update_rename_button_current_tab_name()
        if tab_index != self.preset_tab_comboBox.activated_preset_id:
            self.preset_tab_set_default_button.set_activated()
        else:
            self.preset_tab_set_default_button.set_disabled()

    def update_rename_button_current_tab_name(self):
        self.preset_tab_rename_button.current_preset_name = (
            self.preset_tab_comboBox.currentText()
        )

    def create_new_preset_tab(self):
        self.preset_tabs.append(PresetTabWidget(SingleDefaultPresetsData()))
        self.preset_editor_layout.replaceWidget(
            self.current_preset_tab, self.preset_tabs[-1]
        )
        self.current_preset_tab.hide()
        self.preset_tabs[-1].show()
        self.current_preset_tab = self.preset_tabs[-1]
        self.preset_counter += 1
        self.current_tab_index = self.preset_counter - 1
        self.update_rename_button_current_tab_name()
        if self.preset_counter >= 2:
            self.preset_tab_delete_button.show()
        self.preset_tab_set_default_button.set_activated()

    def delete_current_tab(self):
        self.preset_counter -= 1
        index_to_delete = self.current_tab_index
        if index_to_delete != 0:
            to_switch_tab_index = index_to_delete - 1
            self.current_tab_index = to_switch_tab_index
        else:
            to_switch_tab_index = index_to_delete + 1
            self.current_tab_index = index_to_delete
        self.preset_editor_layout.replaceWidget(
            self.preset_tabs[index_to_delete], self.preset_tabs[to_switch_tab_index]
        )
        self.preset_tab_comboBox.delete_tab(
            index_to_remove=index_to_delete, new_selected_index=self.current_tab_index
        )
        self.preset_tabs[index_to_delete].hide()
        self.preset_tabs[index_to_delete].deleteLater()
        del self.preset_tabs[index_to_delete]
        self.current_preset_tab = self.preset_tabs[self.current_tab_index]
        self.current_preset_tab.show()
        self.update_rename_button_current_tab_name()
        if self.preset_counter >= 2:
            self.preset_tab_delete_button.show()
        else:
            self.preset_tab_delete_button.hide()

    def update_current_preset_name(self, new_name):
        self.preset_tab_comboBox.setItemText(self.current_tab_index, new_name)
        self.preset_tab_comboBox.updateText(new_name)
        self.update_rename_button_current_tab_name()

    def update_default_preset(self):
        new_default_preset_id = self.preset_tab_comboBox.currentIndex()
        self.preset_tab_set_default_button.set_disabled()
        self.preset_tab_comboBox.set_activated_preset_id(new_default_preset_id)
        self.preset_tab_comboBox.updateText(self.preset_tab_comboBox.currentText())

    def showEvent(self, a0: QtGui.QShowEvent) -> None:
        super().showEvent(a0)
        self.setFixedHeight(self.size().height())

    def disable_question_mark_window(self):
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, on=False)

    def execute(self):
        if self.preset_counter >= 2:
            self.preset_tab_delete_button.show()
        else:
            self.preset_tab_delete_button.hide()
        self.exec()
