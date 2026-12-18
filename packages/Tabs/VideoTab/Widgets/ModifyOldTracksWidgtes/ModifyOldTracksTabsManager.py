from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QTabWidget, QToolButton, QVBoxLayout, QWidget

from packages.Startup.I18n import tr
from packages.Startup.Options import Options
from packages.Startup.PreDefined import (
    AllAudiosLanguages,
    AllSubtitlesLanguages,
    AllVideosLanguages,
)
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.VideoTab.Widgets.ModifyOldTracksWidgtes.OldTracksTable import (
    OldTracksTable,
)


class ModifyOldTracksTabsManager(QTabWidget):
    current_selected_track_changed = Signal(list)

    def __init__(self):
        super().__init__()
        self.video_tab = OldTracksTable(
            original_setting=GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING_ORIGINAL,
            current_setting=GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING,
            tracks_info=GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_INFO,
            all_languages=AllVideosLanguages,
            all_track_names=Options.Video_Favorite_Track_Names,
            allow_delay=False,
        )
        self.subtitle_tab = OldTracksTable(
            original_setting=GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING_ORIGINAL,
            current_setting=GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING,
            tracks_info=GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_INFO,
            all_languages=AllSubtitlesLanguages,
            all_track_names=Options.Subtitle_Favorite_Track_Names,
        )
        self.audio_tab = OldTracksTable(
            original_setting=GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING_ORIGINAL,
            current_setting=GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING,
            tracks_info=GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_INFO,
            all_languages=AllAudiosLanguages,
            all_track_names=Options.Audio_Favorite_Track_Names,
        )
        self.video_tab_page = self.make_tab_page(self.video_tab)
        self.subtitle_tab_page = self.make_tab_page(self.subtitle_tab)
        self.audio_tab_page = self.make_tab_page(self.audio_tab)
        self.addTab(self.video_tab_page, tr("Videos"))
        self.addTab(self.subtitle_tab_page, tr("Subtitles"))
        self.addTab(self.audio_tab_page, tr("Audios"))
        self.video_tab.selected_track_changed.connect(
            self.update_current_selected_video_track
        )
        self.subtitle_tab.selected_track_changed.connect(
            self.update_current_selected_subtitle_track
        )
        self.audio_tab.selected_track_changed.connect(
            self.update_current_selected_audio_track
        )

    def make_tab_page(self, table: OldTracksTable) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout = QVBoxLayout()
        buttons_layout.addStretch(stretch=1)
        move_up_button = QToolButton()
        move_up_button.setArrowType(Qt.ArrowType.UpArrow)
        move_up_button.setToolTip(tr("Move track up (Ctrl+Up)"))
        move_down_button = QToolButton()
        move_down_button.setArrowType(Qt.ArrowType.DownArrow)
        move_down_button.setToolTip(tr("Move track down (Ctrl+Down)"))
        buttons_layout.addWidget(move_up_button)
        buttons_layout.addWidget(move_down_button)
        buttons_layout.addStretch(stretch=1)
        layout.addLayout(buttons_layout)
        layout.addWidget(table, stretch=10)
        table.move_up_button = move_up_button
        table.move_down_button = move_down_button
        move_up_button.clicked.connect(
            lambda: (table.move_row_up(), self.update_move_buttons(table))
        )
        move_down_button.clicked.connect(
            lambda: (table.move_row_down(), self.update_move_buttons(table))
        )
        table.currentCellChanged.connect(
            lambda _cr, _cc, _pr, _pc, t=table: self.update_move_buttons(t)
        )
        self.update_move_buttons(table)
        return page

    def update_move_buttons(self, table: OldTracksTable) -> None:
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            table.move_up_button.setEnabled(False)
            table.move_down_button.setEnabled(False)
            return
        current_row = table.currentRow()
        table.move_up_button.setEnabled(current_row > 0)
        table.move_down_button.setEnabled(0 <= current_row < table.rowCount() - 1)

    def update_current_selected_video_track(self, new_track_id):
        self.current_selected_track_changed.emit(["video", new_track_id])

    def update_current_selected_subtitle_track(self, new_track_id):
        self.current_selected_track_changed.emit(["subtitle", new_track_id])

    def update_current_selected_audio_track(self, new_track_id):
        self.current_selected_track_changed.emit(["audio", new_track_id])

    def save_settings(self):
        self.video_tab.save_settings()
        self.subtitle_tab.save_settings()
        self.audio_tab.save_settings()
        GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_MODIFIED_ACTIVATED = (
            self.video_tab.is_there_different_track_setting
        )
        GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_REORDER_ACTIVATED = (
            self.video_tab.is_there_reorder_tracks
        )
        GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_DELETED_ACTIVATED = (
            self.video_tab.is_there_deleted_tracks
        )

        GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_MODIFIED_ACTIVATED = (
            self.subtitle_tab.is_there_different_track_setting
        )
        GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_REORDER_ACTIVATED = (
            self.subtitle_tab.is_there_reorder_tracks
        )
        GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_DELETED_ACTIVATED = (
            self.subtitle_tab.is_there_deleted_tracks
        )

        GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_MODIFIED_ACTIVATED = (
            self.audio_tab.is_there_different_track_setting
        )
        GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_REORDER_ACTIVATED = (
            self.audio_tab.is_there_reorder_tracks
        )
        GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_DELETED_ACTIVATED = (
            self.audio_tab.is_there_deleted_tracks
        )

    def restore_defaults(self):
        self.video_tab.restore_defaults()
        self.subtitle_tab.restore_defaults()
        self.audio_tab.restore_defaults()
        self.update_move_buttons(self.video_tab)
        self.update_move_buttons(self.subtitle_tab)
        self.update_move_buttons(self.audio_tab)
