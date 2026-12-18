import os
from pathlib import Path

from PySide6.QtCore import QMutex, QMutexLocker, QSize, Qt, QThread, Signal
from PySide6.QtGui import QFontMetrics, QMovie
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from packages.Startup.GlobalFiles import SpinnerIconPath
from packages.Startup.I18n import tr
from packages.Tabs.AttachmentTab import FontAnalysis
from packages.Tabs.GlobalSetting import GlobalSetting, get_readable_filesize
from packages.Widgets.MyDialog import MyDialog

WARNING_STYLE = (
    "background-color: #c62828; color: white; padding: 6px; border-radius: 4px;"
)
INFO_STYLE = "background-color: #1565C0; color: white; padding: 6px; border-radius: 4px;"

_ACTIVE_ANALYSIS_WORKERS = set()


def _total_size(paths) -> int:
    total = 0
    for file_path in paths:
        try:
            total += os.path.getsize(file_path)
        except Exception:
            continue
    return total


def get_episode_rows() -> int:
    video_rows = len(GlobalSetting.VIDEO_FILES_LIST)
    subtitle_rows = 0
    for subtitle_list in GlobalSetting.SUBTITLE_FILES_ABSOLUTE_PATH_LIST.values():
        subtitle_rows = max(subtitle_rows, len(subtitle_list))
    return max(video_rows, subtitle_rows)


def get_checked_attachment_paths() -> list[str]:
    result = []
    for i in range(len(GlobalSetting.ATTACHMENT_FILES_ABSOLUTE_PATH_LIST)):
        if GlobalSetting.ATTACHMENT_FILES_CHECKING_LIST[i]:
            result.append(GlobalSetting.ATTACHMENT_FILES_ABSOLUTE_PATH_LIST[i])
    return result


def get_all_attachment_paths() -> list[str]:
    if GlobalSetting.ATTACHMENT_EXPERT_MODE:
        result = []
        for path_data in GlobalSetting.ATTACHMENT_PATH_DATA_LIST:
            result.extend(path_data.files_list)
        return result
    return get_checked_attachment_paths()


class SeriesSummaryWorker(QThread):
    episode_signal = Signal(int, dict)
    finished_signal = Signal(dict)
    progress_signal = Signal(int)

    def __init__(self, attachment_paths, episode_labels, parent=None):
        super().__init__(parent)
        _ACTIVE_ANALYSIS_WORKERS.add(self)
        self.finished.connect(self._discard_from_registry)
        self.attachment_paths = list(attachment_paths)
        self.episode_labels = list(episode_labels)
        self._mutex = QMutex()
        self._requested_episode = None

    def request_episode(self, episode_index):
        with QMutexLocker(self._mutex):
            self._requested_episode = episode_index

    def _take_requested_episode(self):
        with QMutexLocker(self._mutex):
            requested = self._requested_episode
            self._requested_episode = None
            return requested

    def _discard_from_registry(self):
        _ACTIVE_ANALYSIS_WORKERS.discard(self)

    def run(self):
        self._run_analysis()

    def _run_analysis(self):
        episode_count = get_episode_rows()
        used_families = set()
        family_display = {}
        embedded_fonts_all = []
        embedded_subs_all = []
        embedded_size = 0
        used_paths = set()
        order = list(range(episode_count))
        position = 0
        while position < len(order):
            if self.isInterruptionRequested():
                return
            requested = self._take_requested_episode()
            if requested is not None and requested in order[position:]:
                order.remove(requested)
                order.insert(position, requested)
            episode_index = order[position]
            position += 1
            video_path = None
            if episode_index < len(GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST):
                video_path = GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST[episode_index]
            self.progress_signal.emit(episode_index)
            embedded_fonts = []
            embedded_subs = []
            if GlobalSetting.ATTACHMENT_FILTER_EMBEDDED_FONTS and video_path:
                embedded_fonts, embedded_subs = FontAnalysis.extract_embedded_assets(
                    video_path
                )
            embedded_fonts = list(embedded_fonts)
            embedded_subs = list(embedded_subs)
            subtitle_groups = FontAnalysis.get_episode_subtitle_groups(episode_index)
            if embedded_subs:
                subtitle_groups = subtitle_groups + [
                    (-1, str(subtitle_path)) for subtitle_path in embedded_subs
                ]
            if GlobalSetting.ATTACHMENT_EXPERT_MODE:
                if len(GlobalSetting.ATTACHMENT_PATH_DATA_LIST) > episode_index:
                    source_paths = GlobalSetting.ATTACHMENT_PATH_DATA_LIST[
                        episode_index
                    ].files_list.copy()
                else:
                    source_paths = []
            else:
                source_paths = list(self.attachment_paths)
            if GlobalSetting.ATTACHMENT_FILTER_EMBEDDED_FONTS:
                embedded_fonts_all.extend(embedded_fonts)
                embedded_subs_all.extend(str(path) for path in embedded_subs)
                embedded_size += _total_size(embedded_fonts)
                source_paths = source_paths + [str(path) for path in embedded_fonts]
            if subtitle_groups:
                info = FontAnalysis.analyze_subtitle_groups(source_paths, subtitle_groups)
                for group in info["groups"]:
                    if group.get("tab_index") == -1:
                        group["track_info"] = (
                            FontAnalysis.get_embedded_subtitle_track_info(group["path"])
                        )
                    used_families.update(group["families"])
                    evidence = group["evidence"]
                    for family_key, family_evidence in evidence.items():
                        display = family_evidence.get("display")
                        if display:
                            family_display.setdefault(family_key, display)
            else:
                info = {
                    "groups": [],
                    "family_files": {},
                    "attachment_families": set(),
                    "missing_custom": [],
                    "missing_system": [],
                    "family_display": {},
                }
            total_size = get_readable_filesize(size_bytes=_total_size(source_paths))
            episode_label = (
                self.episode_labels[episode_index]
                if episode_index < len(self.episode_labels)
                else tr(
                    "Episode {number}",
                    number=episode_index + 1,
                )
            )
            embedded_info = ""
            if GlobalSetting.ATTACHMENT_FILTER_EMBEDDED_FONTS:
                embedded_info = tr(
                    " - {fonts} font(s) and {subs} subtitle track(s) "
                    "embedded in this MKV",
                    fonts=len(embedded_fonts),
                    subs=len(embedded_subs),
                )
            subtitle_paths = [path for _, path in subtitle_groups]
            filter_active = bool(GlobalSetting.ATTACHMENT_FILTER_UNUSED_FONTS)
            kept = FontAnalysis.filter_and_trim_attachments(
                source_paths, subtitle_paths, filter_active, False
            )
            if filter_active:
                kept_size = get_readable_filesize(size_bytes=_total_size(kept))
                if GlobalSetting.ATTACHMENT_TRIM_UNUSED_GLYPHS:
                    final = FontAnalysis.filter_and_trim_attachments(
                        source_paths, subtitle_paths, True, True
                    )
                    final_size = get_readable_filesize(size_bytes=_total_size(final))
                    info_message = tr(
                        "{episode} keeps {kept} of {total} fonts "
                        "({kept_size} instead of {total_size})\n"
                        "trimmed {trimmed} of {kept_count} files "
                        "({final_size} instead of {kept_size}){embedded}",
                        episode=episode_label,
                        kept=len(kept),
                        total=len(source_paths),
                        kept_size=kept_size,
                        total_size=total_size,
                        trimmed=len(final),
                        kept_count=len(kept),
                        final_size=final_size,
                        embedded=embedded_info,
                    )
                else:
                    info_message = tr(
                        "{episode} keeps {kept} of {total} fonts "
                        "({kept_size} instead of {total_size}){embedded}",
                        episode=episode_label,
                        kept=len(kept),
                        total=len(source_paths),
                        kept_size=kept_size,
                        total_size=total_size,
                        embedded=embedded_info,
                    )
            else:
                info_message = tr(
                    "{episode}: the 'Attach Only Fonts Used by Subtitles' "
                    "option is off, so all attached fonts would be muxed "
                    "({files} files, {size}).{embedded}",
                    episode=episode_label,
                    files=len(source_paths),
                    size=total_size,
                    embedded=embedded_info,
                )
            if subtitle_groups and filter_active:
                used_paths.update(kept)
            banner_text = ""
            banner_style = None
            if info["missing_custom"]:
                banner_text = tr(
                    "Fonts used by these subtitles but not attached, and not "
                    "standard system fonts:\n"
                ) + ", ".join(
                    info["family_display"].get(family, family)
                    for family in info["missing_custom"]
                )
                banner_style = WARNING_STYLE
            elif info["missing_system"]:
                banner_text = tr(
                    "Standard system fonts used (not attached; the player will "
                    "use its local fallback):\n"
                ) + ", ".join(
                    info["family_display"].get(family, family)
                    for family in info["missing_system"]
                )
                banner_style = INFO_STYLE
            self.episode_signal.emit(
                episode_index,
                {
                    "info": info,
                    "info_message": info_message,
                    "banner_text": banner_text,
                    "banner_style": banner_style,
                },
            )
        # Dedupe by path: the same embedded font extracted per episode must
        # not inflate the global totals.
        existing_paths = sorted(
            {
                str(file_path)
                for file_path in list(self.attachment_paths) + list(embedded_fonts_all)
                if file_path and os.path.isfile(file_path)
            }
        )
        attachment_families = FontAnalysis.get_families_in_attachments(existing_paths)
        missing = set(used_families) - attachment_families
        missing_custom = sorted(
            family for family in missing if not FontAnalysis.is_common_system_font(family)
        )
        missing_system = sorted(
            family for family in missing if FontAnalysis.is_common_system_font(family)
        )
        unique_paths = FontAnalysis.dedupe_attachments(existing_paths)
        unique_used_paths = FontAnalysis.dedupe_attachments(sorted(used_paths))
        result = {
            "families": sorted(used_families),
            "missing_custom": [
                family_display.get(family, family) for family in missing_custom
            ],
            "missing_system": [
                family_display.get(family, family) for family in missing_system
            ],
            "total_count": len(existing_paths),
            "total_size": _total_size(existing_paths),
            "unique_count": len(unique_paths),
            "unique_size": _total_size(unique_paths),
            "used_count": len(used_paths),
            "used_size": _total_size(used_paths),
            "used_unique_count": len(unique_used_paths),
            "used_unique_size": _total_size(unique_used_paths),
            "embedded_font_count": len(embedded_fonts_all),
            "embedded_size": embedded_size,
            "embedded_sub_count": len(embedded_subs_all),
        }
        self.finished_signal.emit(result)


class FontsAnalysisDialog(MyDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Fonts Analysis"))
        self.setModal(True)
        self.resize(980, 640)

        self.episode_combo = QComboBox()
        self.episode_combo.currentIndexChanged.connect(self.refresh_episode)

        self.banner_label = QLabel("")
        self.banner_label.setWordWrap(True)
        self.banner_label.hide()

        self._closed = False
        self._episode_cache = {}
        self._all_episodes_received = False
        self.load_icon_movie = QMovie(str(SpinnerIconPath))
        self.load_icon_movie.setScaledSize(QSize(22, 22))
        self.load_icon_movie.setSpeed(120)
        self.load_icon_label = QLabel()
        self.load_icon_label.setMovie(self.load_icon_movie)
        self.loading_text_label = QLabel("")
        self.loading_layout = QHBoxLayout()
        self.loading_layout.setContentsMargins(0, 0, 0, 0)
        self.loading_layout.setSpacing(8)
        self.loading_layout.addWidget(self.load_icon_label)
        self.loading_layout.addWidget(self.loading_text_label)
        self.loading_layout.addStretch(1)
        self.loading_widget = QWidget()
        self.loading_widget.setLayout(self.loading_layout)
        self.loading_widget.hide()

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            [tr("Subtitle Track"), tr("Fonts"), tr("Evidence")]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Interactive
        )
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.table.setColumnWidth(0, 300)
        self.table.setWordWrap(True)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.verticalScrollBar().setSingleStep(
            QFontMetrics(self.table.font()).lineSpacing()
        )
        self.table.viewport().installEventFilter(self)

        self.episode_info_label = QLabel("")
        self.episode_info_label.setWordWrap(True)

        self.global_info_label = QLabel("")
        self.global_info_label.setWordWrap(True)
        self.global_info_label.setStyleSheet("color: #807F7F;")

        self.close_button = QPushButton(tr("Close"))
        self.close_button.clicked.connect(self.close)

        self.top_layout = QHBoxLayout()
        self.top_layout.addWidget(QLabel(tr("Episode:")))
        self.top_layout.addWidget(self.episode_combo, 1)

        self.main_layout = QVBoxLayout()
        self.main_layout.addLayout(self.top_layout)
        self.main_layout.addWidget(self.banner_label)
        self.main_layout.addWidget(self.loading_widget)
        self.main_layout.addWidget(self.table, 1)
        self.main_layout.addWidget(self.episode_info_label)
        self.main_layout.addWidget(self.global_info_label)
        self.main_layout.addWidget(
            self.close_button, alignment=Qt.AlignmentFlag.AlignRight
        )
        self.main_layout.setContentsMargins(20, 20, 20, 20)
        self.setLayout(self.main_layout)

        self.attachment_paths = get_checked_attachment_paths()
        self.episode_count = get_episode_rows()

        episode_labels = []
        for i in range(self.episode_count):
            if i < len(GlobalSetting.VIDEO_FILES_LIST):
                episode_labels.append(Path(GlobalSetting.VIDEO_FILES_LIST[i]).name)
            else:
                episode_labels.append(tr("Episode {number} (no video)", number=i + 1))

        if self.episode_count > 0:
            self.episode_combo.addItems(episode_labels)
            self.episode_combo.setCurrentIndex(0)
            self.global_info_label.setText(tr("Analyzing episodes and embedded fonts…"))
        else:
            self.episode_combo.setEnabled(False)
            self.global_info_label.setText(
                tr(
                    "No videos or subtitles loaded. Open the Video/Subtitle/Groups "
                    "tabs to see the per-episode font breakdown."
                )
            )

        self.worker = SeriesSummaryWorker(get_all_attachment_paths(), episode_labels)
        self.worker.progress_signal.connect(self.update_loading_progress)
        self.worker.episode_signal.connect(self.handle_episode_result)
        self.worker.finished_signal.connect(self.update_global_info)
        self.worker.finished_signal.connect(self._global_analysis_done)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.start()

    def _set_loading_visible(self, visible):
        self.loading_widget.setVisible(visible)
        if visible:
            self.load_icon_movie.start()
        else:
            self.load_icon_movie.stop()

    def update_loading_progress(self, episode_index):
        if self._closed:
            return
        self.loading_text_label.setText(
            tr(
                "Analyzing episode {current}/{total}…",
                current=episode_index + 1,
                total=self.episode_count,
            )
        )

    def handle_episode_result(self, episode_index, result):
        if self._closed:
            return
        self._episode_cache[episode_index] = result
        if self.episode_combo.currentIndex() == episode_index:
            self._render_episode_result(result)

    def _global_analysis_done(self, _result):
        if self._closed:
            return
        self._all_episodes_received = True
        self._set_loading_visible(False)

    def _render_episode_result(self, result):
        self.banner_label.hide()
        self.table.clearContents()
        self.update_fonts_table(result["info"])
        self.episode_info_label.setText(result["info_message"])
        if result.get("banner_text"):
            self.banner_label.setStyleSheet(result.get("banner_style") or INFO_STYLE)
            self.banner_label.setText(result["banner_text"])
            self.banner_label.show()
        if self._all_episodes_received:
            self._set_loading_visible(False)

    def refresh_episode(self, *_):
        self.banner_label.hide()
        self.table.clearContents()
        episode_index = self.episode_combo.currentIndex()
        if self.episode_count == 0 or episode_index < 0:
            self.episode_info_label.setText("")
            return
        cached = self._episode_cache.get(episode_index)
        if cached is not None:
            self._render_episode_result(cached)
        else:
            self.episode_info_label.setText("")
            self._set_loading_visible(True)
            worker = getattr(self, "worker", None)
            if worker is not None:
                worker.request_episode(episode_index)

    def _subtitle_track_cell(self, group) -> tuple[str, str]:
        """Cell of the subtitle-track column: first line is the track name that ends
        up in the MKV (mkvmerge name for embedded tracks, the muxing name for
        external ones), second line the language, track number/flags and the source
        file. The tooltip keeps the full path plus the ASS [Script Info] title."""
        group_path = group["path"]
        group_name = Path(group_path).name
        tab_index = group["tab_index"]
        track_info = group.get("track_info") or {}
        is_embedded = tab_index == -1
        if is_embedded:
            track_name = track_info.get("name") or ""
            language = track_info.get("language") or ""
        else:
            track_name = GlobalSetting.SUBTITLE_TRACK_NAME.get(tab_index) or ""
            language = GlobalSetting.SUBTITLE_LANGUAGE.get(tab_index) or ""
        number = track_info.get("number")
        track_id = track_info.get("id") or ""
        details = []
        if is_embedded:
            if language:
                details.append(language)
            if number is not None:
                details.append(tr("track #{number}", number=number))
            if track_id and str(number) != track_id:
                details.append(f"t{track_id}")
            if track_info.get("default"):
                details.append(tr("default"))
            if track_info.get("forced"):
                details.append(tr("forced"))
            details.append(tr("embedded"))
        else:
            details.append(tr("Group {number}", number=tab_index))
            if language:
                details.append(language)
            if track_name and group_name != track_name:
                details.append(group_name)
        if track_name:
            title_line = track_name
        elif is_embedded:
            title_line = (
                tr("Embedded subtitle track #{number}", number=number)
                if number is not None
                else tr("Embedded subtitle track")
            )
        else:
            title_line = group_name
        tooltip_lines = []
        if track_name:
            tooltip_lines.append(tr("Track name: {name}", name=track_name))
        if language:
            tooltip_lines.append(tr("Language: {language}", language=language))
        if is_embedded:
            if number is not None:
                tooltip_lines.append(tr("Track number: {number}", number=number))
            if track_id:
                tooltip_lines.append(tr("Track id: {id}", id=track_id))
            flags = [
                label
                for label, enabled in (
                    (tr("default"), track_info.get("default")),
                    (tr("forced"), track_info.get("forced")),
                )
                if enabled
            ]
            if flags:
                tooltip_lines.append(tr("Flags: {flags}", flags=", ".join(flags)))
        else:
            tooltip_lines.append(tr("Subtitle tab: {tab}", tab=tab_index))
        tooltip_lines.append(tr("Source: {path}", path=group_path))
        subtitle_title = FontAnalysis.get_subtitle_title(group_path)
        if subtitle_title and subtitle_title != track_name:
            tooltip_lines.append(tr("ASS title: {title}", title=subtitle_title))
        details_text = " · ".join(details)
        cell_text = f"{title_line}\n{details_text}" if details_text else title_line
        return cell_text, "\n".join(tooltip_lines)

    def update_fonts_table(self, info):
        groups = info["groups"]
        self.table.setRowCount(len(groups))
        for group_index, group in enumerate(groups):
            header_text, header_tooltip = self._subtitle_track_cell(group)
            header_item = QTableWidgetItem(header_text)
            header_item.setToolTip(header_tooltip)
            header_item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            self.table.setItem(group_index, 0, header_item)

            fonts_text = ""
            evidence_text = ""
            families = sorted(group["families"])
            if not families:
                fonts_text = tr(
                    "(no usable font info; if only SRT/PGS, all fonts are kept)"
                )
                evidence_text = "-"
                entries = []
            else:
                family_lines = []
                evidence_lines = []
                entries = []
                family_files = info["family_files"]
                family_display = info["family_display"]
                for family in sorted(families):
                    evidence = group["evidence"].get(family, {})
                    display = family_display.get(family, family)
                    if family in info["attachment_families"]:
                        for item in family_files[family]:
                            family_lines.append("✓  " + item["display"])
                            entries.append(
                                {
                                    "kind": "file",
                                    "text": "✓  " + item["display"],
                                    "name": item["display"],
                                    "file": item["file"],
                                    "family": family,
                                    "repeats": item["repeats"],
                                }
                            )
                    elif family in info["missing_custom"]:
                        mark = "✗"
                        family_lines.append(mark + "  " + display)
                        entries.append(
                            {
                                "kind": "family",
                                "status": "missing_custom",
                                "text": "✗  " + display,
                                "family": family,
                            }
                        )
                    else:
                        mark = "⚠"
                        family_lines.append(mark + "  " + display)
                        entries.append(
                            {
                                "kind": "family",
                                "status": "missing_system",
                                "text": "⚠  " + display,
                                "family": family,
                            }
                        )
                    mechanisms = self._evidence_mechanisms(evidence)
                    if mechanisms:
                        evidence_lines.append(f"[{display}]")
                        evidence_lines.extend(m for m in mechanisms)
                        evidence_lines.append("")
                fonts_text = "\n".join(family_lines)
                evidence_text = "\n".join(evidence_lines).strip()
                if evidence_text == "":
                    evidence_text = "—"
            fonts_item = QTableWidgetItem(fonts_text)
            evidence_item = QTableWidgetItem(evidence_text)
            fonts_item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            evidence_item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            fonts_item.setToolTip(self._entries_tooltip(entries))
            self.table.setItem(group_index, 1, fonts_item)
            self.table.setItem(group_index, 2, evidence_item)
        self.table.resizeRowsToContents()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        table = getattr(self, "table", None)
        if table is not None and table.rowCount() > 0:
            self.table.resizeRowsToContents()

    def showEvent(self, event):
        super().showEvent(event)
        table = getattr(self, "table", None)
        if table is not None and table.rowCount() > 0:
            self.table.resizeRowsToContents()

    def _evidence_mechanisms(self, evidence) -> list[str]:
        mechanisms = []
        style_counts = evidence.get("styles")
        if style_counts:
            for style, count in sorted(style_counts.items()):
                mechanisms.append(
                    tr(
                        "Style '{style}' -> Fontname field -> {count} dialogue lines",
                        style=style,
                        count=count,
                    )
                )
        fn_count = evidence.get("fn_count", 0)
        if fn_count:
            mechanisms.append(
                tr(
                    "\\fn override in the Text field -> {count}",
                    count=fn_count,
                )
            )
        reset_counts = evidence.get("resets")
        if reset_counts:
            for style, count in sorted(reset_counts.items()):
                mechanisms.append(
                    tr(
                        "\\r reset to Style '{style}' -> Fontname field -> {count}",
                        style=style,
                        count=count,
                    )
                )
        if evidence.get("fallback"):
            mechanisms.append(tr("fallback: no parseable events, all styles counted"))
        return mechanisms or [tr("no usable evidence")]

    def eventFilter(self, obj, event):
        # Fonts cells carry a combined tooltip via QTableWidgetItem.setToolTip;
        # no custom hit-testing (fragile across DPI/word-wrap/font changes).
        return super().eventFilter(obj, event)

    def _entries_tooltip(self, entries) -> str:
        """Combined tooltip for the fonts cell: no fragile per-line hit-testing."""
        lines = []
        for entry in entries or []:
            if entry["kind"] == "file":
                parts = [
                    entry["name"],
                    tr("File: {path}", path=entry["file"]),
                ]
                if entry["repeats"] > 1:
                    parts.append(
                        tr(
                            "Repeated {times} times (identical content)",
                            times=entry["repeats"],
                        )
                    )
                parts.append(tr("Family: {family}", family=entry["family"]))
                lines.append("\n".join(parts))
            else:
                lines.append(self._family_entry_tooltip(entry))
        return "\n\n".join(lines)

    def _family_entry_tooltip(self, entry) -> str:
        family = entry["family"]
        if entry["status"] == "missing_custom":
            return tr(
                "Family '{family}' is used by the subtitles but no matching "
                "font file is attached.\n\n"
                "Add this font (plus any bold/italic variants the styled "
                "subtitles may use) so the subtitles render as intended.",
                family=family,
            )
        return tr(
            "Family '{family}' is used by the subtitles but no matching font "
            "file is attached.\n\n"
            "You may already have it installed in your operating system, "
            "so the subtitles will fall back to it.",
            family=family,
        )

    def update_global_info(self, result):
        if self._closed:
            return
        total_count = result["total_count"]
        total_size = get_readable_filesize(size_bytes=result["total_size"])
        unique_count = result["unique_count"]
        unique_size = get_readable_filesize(size_bytes=result["unique_size"])
        used_count = result["used_count"]
        used_size = get_readable_filesize(size_bytes=result["used_size"])
        used_unique_count = result.get("used_unique_count", 0)
        used_unique_size = get_readable_filesize(
            size_bytes=result.get("used_unique_size", 0)
        )
        embedded_font_count = result.get("embedded_font_count", 0)
        embedded_size = get_readable_filesize(size_bytes=result.get("embedded_size", 0))
        embedded_sub_count = result.get("embedded_sub_count", 0)
        video_count = len(GlobalSetting.VIDEO_FILES_ABSOLUTE_PATH_LIST)
        text_items = []
        if embedded_font_count > 0:
            external_count = total_count - embedded_font_count
            line = tr(
                "{videos} videos: {fonts} font(s) embedded in the MKVs ({size})",
                videos=video_count,
                fonts=embedded_font_count,
                size=embedded_size,
            )
            if external_count > 0:
                line += tr(" + {count} external attachment(s)", count=external_count)
            line += tr(
                " -> {count} unique after dedupe ({size})",
                count=unique_count,
                size=unique_size,
            )
            if used_unique_count > 0:
                line += tr(
                    " -> {count} actually used by the subtitles ({size})",
                    count=used_unique_count,
                    size=used_unique_size,
                )
            text_items.append(line)
            if used_count > 0:
                text_items.append(
                    tr(
                        "In total {used} of the {total} of attachments will be "
                        "muxed ({files} file(s) across the {episodes} episodes).",
                        used=used_size,
                        total=total_size,
                        files=used_count,
                        episodes=video_count,
                    )
                )
            if embedded_sub_count > 0:
                text_items.append(
                    tr(
                        "{count} ASS/SSA subtitle track(s) found embedded in the videos",
                        count=embedded_sub_count,
                    )
                )
        elif total_count > 0:
            line = tr(
                "Attachments folder: {files} files ({size}) -> "
                "{unique} unique after dedupe ({unique_size})",
                files=total_count,
                size=total_size,
                unique=unique_count,
                unique_size=unique_size,
            )
            if used_unique_count > 0:
                line += tr(
                    " -> {count} actually used by the subtitles ({size})",
                    count=used_unique_count,
                    size=used_unique_size,
                )
            text_items.append(line)
            if used_count > 0:
                text_items.append(
                    tr(
                        "In total {used} of the {total} of attachments will be "
                        "muxed ({files} file(s) across the {episodes} episodes).",
                        used=used_size,
                        total=total_size,
                        files=used_count,
                        episodes=video_count,
                    )
                )
        else:
            text_items.append(tr("No attachments loaded."))
        if result["missing_custom"]:
            text_items.append(
                tr("Used but not attached (not standard system fonts): ")
                + ", ".join(result["missing_custom"])
            )
        if result["missing_system"]:
            text_items.append(
                tr("Used standard system fonts (fallback): ")
                + ", ".join(result["missing_system"])
            )
        self.global_info_label.setText("\n".join(text_items))

    def closeEvent(self, event):
        self._closed = True
        self.load_icon_movie.stop()
        worker = getattr(self, "worker", None)
        if worker is not None:
            worker.requestInterruption()
            worker.wait(3000)
            try:
                worker.progress_signal.disconnect()
                worker.episode_signal.disconnect()
                worker.finished_signal.disconnect()
            except (RuntimeError, TypeError):
                pass
        super().closeEvent(event)

    def execute(self):
        self.exec()
