from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics, QResizeEvent
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QLabel, QTableWidgetItem

from packages.Startup.I18n import tr
from packages.Tabs.VideoTab.Widgets.ModifyOldTracksWidgtes.TrackInfoTableColumnsID import (
    TrackInfoTableColumnsID,
)
from packages.Widgets.GreenTikCell import GreenTikCell
from packages.Widgets.RedCrossCell import RedCrossCell
from packages.Widgets.SingleOldTrackData import SingleOldTrackData
from packages.Widgets.TableWidget import TableWidget

_InfoKey = tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]


def format_audio_channels(channels: str) -> str:
    """Format a raw audio channel count (from mkvmerge -J) for display.

    Conventional layouts: 6 channels is usually 5.1, 8 is usually 7.1.
    Unusual counts fall through as-is.
    """
    friendly_names = {
        "1": "1.0",
        "2": "2.0",
        "3": "2.1",
        "4": "4.0",
        "5": "5.0",
        "6": "5.1",
        "7": "6.1",
        "8": "7.1",
    }
    return friendly_names.get(str(channels).strip(), str(channels))


class TrackInfoTable(TableWidget):
    def __init__(self):
        super().__init__()
        self.column_ids = TrackInfoTableColumnsID()
        self.setColumnCount(len(self.column_ids.columns_name))
        self.horizontal_header = None
        self.tracks_info: list[list[SingleOldTrackData]] = [[]]
        self.video_names = []
        self._user_resized: set[int] = set()
        self._auto_sizing = False
        self._last_info_key: _InfoKey | None = None
        self.setRowCount(0)
        self.force_no_selection()
        self.create_horizontal_header()
        self.setup_horizontal_header()
        self.setup_columns()
        self.connect_signals()

    def connect_signals(self):
        # Only the user-resize marker listens to sectionResized. The growers
        # below run from setup_info/resizeEvent only: connecting them here
        # too made every programmatic resize look manual and re-grew columns
        # as a side effect of dragging any other column.
        self.horizontalHeader().sectionResized.connect(self.mark_user_resized)

    def mark_user_resized(self, logical_index: int, old_size: int, new_size: int) -> None:
        # Manual header drags are remembered for the session so later
        # automatic sizing never overrides them. Programmatic resizes run
        # with _auto_sizing set and are ignored here.
        if not self._auto_sizing and old_size != new_size:
            self._user_resized.add(logical_index)

    def setup_columns(self):
        for column_id in range(len(self.column_ids.columns_name)):
            self.set_column_name(
                column_index=column_id,
                name=tr(self.column_ids.columns_name[column_id]),
            )

    def set_column_name(self, column_index, name):
        column = QTableWidgetItem(name)
        column.setTextAlignment(
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        )
        self.setHorizontalHeaderItem(column_index, column)

    def force_no_selection(self):
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)

    def create_horizontal_header(self):
        self.horizontal_header = self.horizontalHeader()

    def setup_horizontal_header(self):
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Video_Name, QHeaderView.ResizeMode.Stretch
        )
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Found, QHeaderView.ResizeMode.Fixed
        )
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Is_Default, QHeaderView.ResizeMode.Fixed
        )
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Is_Forced, QHeaderView.ResizeMode.Fixed
        )
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Track_Name, QHeaderView.ResizeMode.Interactive
        )
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Track_Language, QHeaderView.ResizeMode.Interactive
        )
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Format, QHeaderView.ResizeMode.Interactive
        )
        self.horizontal_header.setSectionResizeMode(
            self.column_ids.Channels, QHeaderView.ResizeMode.Fixed
        )

    def set_channels_visible(self, visible: bool):
        # Channels only carries audio data: hide the column elsewhere so it
        # never takes space in the video/subtitle tabs. Refit on show so a
        # previously hidden column never comes back truncated.
        self._auto_sizing = True
        try:
            self.setColumnHidden(self.column_ids.Channels, not visible)
            if visible:
                self.resize_column_to_contents_with_header_min(self.column_ids.Channels)
        finally:
            self._auto_sizing = False

    def header_text_width(self, column_id: int) -> int:
        header_text = tr(self.column_ids.columns_name[column_id])
        header_metrics = QFontMetrics(self.horizontal_header.font())
        return int(header_metrics.horizontalAdvance(header_text) + 16)

    def resize_column_to_contents_with_header_min(self, column_id: int) -> None:
        self.resizeColumnToContents(column_id)
        header_minimum = self.header_text_width(column_id)
        if self.columnWidth(column_id) < header_minimum:
            self.setColumnWidth(column_id, header_minimum)

    def content_signature(self) -> _InfoKey:
        return (
            tuple(str(name) for name in self.video_names),
            tuple(
                (track.id, track.track_name, track.language, track.codec, track.channels)
                for video_tracks in self.tracks_info
                for track in video_tracks
            ),
        )

    def auto_size_content_columns(self) -> None:
        for column_id in (
            self.column_ids.Track_Language,
            self.column_ids.Format,
            self.column_ids.Channels,
        ):
            if column_id not in self._user_resized:
                self.resize_column_to_contents_with_header_min(column_id)

    def set_row_value_video_name(self, row_id: int, video_name: str | Path):
        item = QTableWidgetItem(str(video_name))
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(row_id, self.column_ids.Video_Name, item)

    def set_row_value_empty_cell(self, row_id: int, column_id: int):
        self.setCellWidget(row_id, column_id, QLabel())

    def set_row_value_empty_item(self, row_id, column_id):
        item = QTableWidgetItem(" ")
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(row_id, column_id, item)

    def set_row_value_found_track(self, row_id, found):
        if found:
            self.setCellWidget(
                row_id, self.column_ids.Found, GreenTikCell(tool_tip=tr("Track Found"))
            )
        else:
            self.setCellWidget(
                row_id,
                self.column_ids.Found,
                RedCrossCell(tool_tip=tr("Track Not Found")),
            )

    def set_row_value_is_default_track(self, row_id, is_default):
        if is_default:
            self.setCellWidget(
                row_id,
                self.column_ids.Is_Default,
                GreenTikCell(tool_tip=tr("The track is default")),
            )
        else:
            self.setCellWidget(
                row_id,
                self.column_ids.Is_Default,
                RedCrossCell(tool_tip=tr("The track is not default")),
            )

    def set_row_value_is_forced_track(self, row_id, is_forced):
        if is_forced:
            self.setCellWidget(
                row_id,
                self.column_ids.Is_Forced,
                GreenTikCell(tool_tip=tr("The track is forced")),
            )
        else:
            self.setCellWidget(
                row_id,
                self.column_ids.Is_Forced,
                RedCrossCell(tool_tip=tr("The track is not forced")),
            )

    def set_row_value_track_name(self, new_row_id, track_name):
        item = QTableWidgetItem(track_name)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(new_row_id, self.column_ids.Track_Name, item)

    def set_row_value_track_language(self, new_row_id, track_language):
        item = QTableWidgetItem(track_language)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(new_row_id, self.column_ids.Track_Language, item)

    def set_row_value_track_format(self, new_row_id, track_codec):
        item = QTableWidgetItem(track_codec)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(new_row_id, self.column_ids.Format, item)

    def set_row_value_track_channels(self, new_row_id, track_channels):
        item = QTableWidgetItem(format_audio_channels(track_channels))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(new_row_id, self.column_ids.Channels, item)

    def setup_video_names(self):
        self.setRowCount(len(self.video_names))
        for new_row_id in range(len(self.video_names)):
            self.set_row_value_video_name(new_row_id, self.video_names[new_row_id])

    def setup_info(self, track_id):
        for new_row_id in range(len(self.video_names)):
            found_track = False
            for track in self.tracks_info[new_row_id]:
                if int(track.id) == int(track_id):
                    self.set_row_value_found_track(new_row_id, True)
                    self.set_row_value_is_default_track(new_row_id, track.is_default)
                    self.set_row_value_is_forced_track(new_row_id, track.is_forced)
                    self.set_row_value_track_name(new_row_id, track.track_name)
                    self.set_row_value_track_language(new_row_id, track.language)
                    self.set_row_value_track_format(new_row_id, track.codec)
                    self.set_row_value_track_channels(new_row_id, track.channels)
                    found_track = True
                    break
            if not found_track:
                self.set_row_value_found_track(new_row_id, False)
                self.set_row_value_empty_cell(new_row_id, self.column_ids.Is_Default)
                self.set_row_value_empty_cell(new_row_id, self.column_ids.Is_Forced)
                self.set_row_value_empty_item(new_row_id, self.column_ids.Track_Name)
                self.set_row_value_empty_item(new_row_id, self.column_ids.Track_Language)
                self.set_row_value_empty_item(new_row_id, self.column_ids.Format)
                self.set_row_value_empty_item(new_row_id, self.column_ids.Channels)

        # Automatic sizing happens only when the underlying data changes and
        # never overrides columns the user resized by hand (see
        # mark_user_resized). This keeps widths stable across tab switches
        # and row selections within the same dialog session.
        info_key = self.content_signature()
        if info_key != self._last_info_key:
            self._last_info_key = info_key
            self._auto_sizing = True
            try:
                self.check_if_video_name_need_resize_column_to_fit_content(exact=True)
                self.check_if_track_name_need_resize_column_to_fit_content(exact=True)
                self.auto_size_content_columns()
            finally:
                self._auto_sizing = False

    def check_if_video_name_need_resize_column_to_fit_content(self, exact: bool = False):
        if self.column_ids.Video_Name in self._user_resized:
            return
        new_column_width = 0
        for i in range(self.rowCount()):
            item = self.item(i, self.column_ids.Video_Name)
            if item is None:
                continue
            column_font = item.font()
            column_font_metrics = QFontMetrics(column_font)
            new_column_width = max(
                new_column_width,
                column_font_metrics.horizontalAdvance(str(self.video_names[i])),
            )
        new_column_width += 10
        new_column_width = max(
            new_column_width, self.header_text_width(self.column_ids.Video_Name)
        )
        if exact or new_column_width >= self.columnWidth(self.column_ids.Video_Name):
            self.setColumnWidth(self.column_ids.Video_Name, new_column_width)

    def check_if_track_name_need_resize_column_to_fit_content(self, exact: bool = False):
        if self.column_ids.Track_Name in self._user_resized:
            return
        new_column_width = 0
        for i in range(self.rowCount()):
            item = self.item(i, self.column_ids.Track_Name)
            if item is None:
                continue
            column_font = item.font()
            column_font_metrics = QFontMetrics(column_font)
            new_column_width = max(
                new_column_width,
                column_font_metrics.horizontalAdvance(
                    self.item(i, self.column_ids.Track_Name).text()
                ),
            )
        new_column_width += 10
        new_column_width = max(new_column_width, 100)
        new_column_width = max(
            new_column_width, self.header_text_width(self.column_ids.Track_Name)
        )
        if exact or new_column_width >= self.columnWidth(self.column_ids.Track_Name):
            self.setColumnWidth(self.column_ids.Track_Name, new_column_width)

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        self._auto_sizing = True
        try:
            self.check_if_video_name_need_resize_column_to_fit_content()
            self.check_if_track_name_need_resize_column_to_fit_content()
        finally:
            self._auto_sizing = False

    def update_video_name(self, new_video_names_list: list[str | Path]):
        self.video_names = new_video_names_list.copy()
        self.setup_video_names()

    def update_tracks_info(self, new_tracks_info_list):
        self.tracks_info = new_tracks_info_list.copy()
