import json
import logging
import operator
import os
import subprocess
import sys
from pathlib import Path

from packages.Startup import GlobalFiles
from packages.Startup.FileTitle import build_mkvmerge_file_title_command
from packages.Startup.PreDefined import (
    ISO_639_2_LANGUAGES,
    effective_track_language,
    language_codes_match,
    language_display_to_code,
)
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.MuxSetting.Widgets.SingleJobData import SingleJobData
from packages.Widgets.SingleAttachmentData import SingleAttachmentData
from packages.Widgets.SingleTrackData import SingleTrackData


def add_two_spaces() -> str:
    return "  "


def add_double_quotation(string) -> str:
    return add_two_spaces() + '"' + str(string) + '"'


def add_json_line(string) -> str:
    return "\n" + add_double_quotation(string) + ","


def delete_trailing_zero_string(string) -> str:
    return str(int(str(string)))


def check_for_system_backslash_path(string: str | Path) -> str:
    if sys.platform == "win32":
        s = str(string)
        return s.replace("\\", "\\\\")
    return str(string)


def get_attribute(data, attribute, default_value):
    return data.get(attribute) or default_value


def resolve_old_track_language_code(bulk_track: SingleTrackData) -> str:
    """Return the language code to write for an old track.

    Prefers the preserved raw/BCP 47 code so variants like es-419/es-ES
    round-trip exactly; falls back to the display-name mapping.
    """
    code = getattr(bulk_track, "language_code", "") or ""
    if code and code != "[Old]":
        return code
    return language_display_to_code(
        bulk_track.language, fallback_raw=bulk_track.language
    )


def track_language_matches(track: SingleTrackData, chosen_code: str) -> bool:
    """Check a file track against a chosen language code on either the legacy
    or the IETF element, so BCP 47 variants (en vs eng, es-419 vs spa) match."""
    return language_codes_match(track.language, chosen_code) or language_codes_match(
        track.language_code, chosen_code
    )


def is_old_track_language_changed(
    bulk_track: SingleTrackData, original_track: SingleTrackData | None
) -> bool:
    if bulk_track.language == "[Old]":
        return False
    if original_track is None:
        return True
    if bulk_track.language != original_track.language:
        return True
    return str(getattr(bulk_track, "language_code", "") or "").lower() != str(
        getattr(original_track, "language_code", "") or ""
    ).lower()


def is_old_track_name_changed(
    bulk_track: SingleTrackData, original_track: SingleTrackData | None
) -> bool:
    if bulk_track.track_name == "[Old]":
        return False
    if original_track is None:
        return True
    return bulk_track.track_name != original_track.track_name


def is_old_track_flag_changed(new_value: bool | int, original_value: bool | int) -> bool:
    return new_value != original_value


def old_track_delay_seconds(bulk_track) -> float:
    try:
        return float(getattr(bulk_track, "delay", 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def is_old_track_delay_changed(bulk_track, original_track) -> bool:
    new_delay = old_track_delay_seconds(bulk_track)
    old_delay = (
        old_track_delay_seconds(original_track) if original_track is not None else 0.0
    )
    return abs(new_delay - old_delay) > 1e-9


def change_file_extension_to_mkv(file_name, force_mks=False):
    extension = (
        "mks"
        if (force_mks or GlobalSetting.MUX_SETTING_OUTPUT_EXTENSION == "mks")
        else "mkv"
    )
    file_extension_start_index = file_name.rfind(".")
    new_file_name_with_mkv_extension = (
        file_name[:file_extension_start_index] + "." + extension
    )
    return new_file_name_with_mkv_extension


def change_file_extension_to_mkv_with_random_suffix(file_name):
    file_extension_start_index = file_name.rfind(".")
    new_file_name_with_mkv_extension = (
        file_name[:file_extension_start_index]
        + "#"
        + GlobalSetting.RANDOM_OUTPUT_SUFFIX
        + "."
        + GlobalSetting.MUX_SETTING_OUTPUT_EXTENSION
        + " "
    )
    return new_file_name_with_mkv_extension


def check_type_of_track_chosen(track):
    value = ""
    left_bracket_index = track.find("[")
    right_bracket_index = track.rfind("]")
    value = track[left_bracket_index + 1 : right_bracket_index]
    if track.find("Track Id: [") == 0:
        return "id", value
    elif track.find("Language: [") == 0:
        return "lang", value
    elif track.find("Track Name: [") == 0:
        return "name", value


class GetJsonForMkvmergeJob:
    def __init__(self, job: SingleJobData):
        self.job = job
        self.current_track_index = 1
        self.file_info_json = ""
        self.ui_language_command = ""
        self.output_video_command = ""
        self.input_video_command = ""
        self.attachments_attach_command = ""
        self.chapter_attach_command = ""
        self.new_subtitle_append_command = ""
        self.new_audio_append_command = ""
        self.old_video_append_command = ""
        self.old_audio_append_command = ""
        self.old_subtitle_append_command = ""
        self.discard_old_attachments_command = ""
        self.change_default_forced_subtitle_track_setting_source_video_command = ""
        self.change_default_forced_audio_track_setting_source_video_command = ""
        self.specify_video_track_source_video_command = ""
        self.specify_subtitle_track_source_video_command = ""
        self.specify_audio_track_source_video_command = ""
        self.video_default_duration_fps_command = ""
        self.file_title_command = ""
        self.track_order_line = ""
        self.track_order_command = ""
        self.final_command = ""
        self.json_info = ""
        self.tracks_json_info = ""
        self.videos_track_json_info = []  # type: list[SingleTrackData]
        self.subtitles_track_json_info = []  # type: list[SingleTrackData]
        self.audios_track_json_info = []  # type: list[SingleTrackData]
        self.attachments_json_info = []  # type: list[SingleAttachmentData]
        self.setup_commands()
        self.generate_mkvmerge_json_job_file()

    def setup_commands(self):
        self.generate_info_file()
        self.setup_video_track_order()
        self.setup_attachments_options()
        self.setup_chapter_options()
        self.setup_old_video_tracks_options()
        self.setup_new_audio_tracks_options()
        self.setup_old_audio_tracks_options()
        self.setup_audio_track_order()
        self.setup_new_subtitle_tracks_options()
        self.setup_old_subtitle_tracks_options()
        self.setup_subtitle_track_order()
        self.setup_which_old_videos_to_keep()
        self.setup_which_old_subtitles_to_keep()
        self.setup_which_old_audios_to_keep()
        self.make_this_subtitle_default_forced()
        self.make_this_audio_default_forced()
        self.setup_ui_language()
        self.setup_output_video_command()
        self.setup_input_video_command()
        self.setup_video_default_duration_fps_command()
        self.setup_file_title_command()
        self.setup_track_order_command()
        self.setup_final_command()

    def generate_info_file(self):
        if not self.job.has_video:
            # No source container to inspect for this job (e.g. a
            # subtitle/attachment-only .mks output) - there is nothing "old"
            # to keep, reorder, or dedupe attachments against.
            self.json_info = {"tracks": [], "attachments": [], "chapters": []}
        else:
            info_file_path = GlobalFiles.mkvmergeJsonInfoFilePath
            with open(info_file_path, "w+", encoding="UTF-8") as info_file:
                command = (
                    add_double_quotation(GlobalFiles.MKVMERGE_PATH)
                    + " -J "
                    + add_double_quotation(self.job.video_name_absolute)
                )
                subprocess.run(
                    command, shell=True, stdout=info_file, env=GlobalFiles.ENVIRONMENT
                )
            with open(info_file_path, "r", encoding="UTF-8") as info_file:
                self.json_info = json.load(info_file)
        self.tracks_json_info = self.json_info["tracks"]
        for track in self.tracks_json_info:
            new_track_info = SingleTrackData()
            new_track_info.id = str(track["id"])
            new_track_info.is_default = str(
                get_attribute(
                    data=track["properties"],
                    attribute="default_track",
                    default_value="no",
                )
            )
            new_track_info.is_forced = str(
                get_attribute(
                    data=track["properties"], attribute="forced_track", default_value="no"
                )
            )
            new_track_info.language = str(
                get_attribute(
                    data=track["properties"], attribute="language", default_value="eng"
                )
            )
            new_track_info.language_code = str(
                effective_track_language(track["properties"])
            )
            new_track_info.track_name = str(
                get_attribute(
                    data=track["properties"],
                    attribute="track_name",
                    default_value="UnNamedTrackBeBo",
                )
            )
            new_track_info.uid = str(
                get_attribute(
                    data=track["properties"], attribute="uid", default_value="-1"
                )
            )
            if track["type"] == "audio":
                self.audios_track_json_info.append(new_track_info)
            elif track["type"] == "subtitles":
                self.subtitles_track_json_info.append(new_track_info)
            elif track["type"] == "video":
                self.videos_track_json_info.append(new_track_info)
        for attachment in self.json_info["attachments"]:
            new_attachment_info = SingleAttachmentData()
            new_attachment_info.file_name = str(
                get_attribute(
                    data=attachment, attribute="file_name", default_value="no_name.ttf"
                )
            )
            new_attachment_info.id = str(
                get_attribute(data=attachment, attribute="id", default_value="-1")
            )
            new_attachment_info.size = get_attribute(
                data=attachment, attribute="size", default_value=0
            )
            self.attachments_json_info.append(new_attachment_info)

    def setup_attachments_options(self):
        discard_old = self.job.discard_old_attachments
        if discard_old:
            self.discard_old_attachments_command = add_json_line("--no-attachments")
        if len(self.job.attachments_absolute_path) > 0:
            allow_duplicates = self.job.allow_duplicates_attachments
            attachments_list_with_attach_command = []
            for file_to_attach in self.job.attachments_absolute_path:
                file_name_to_attach = os.path.basename(file_to_attach)
                if not discard_old and not allow_duplicates:
                    attachment_already_found = False
                    for attachment in self.attachments_json_info:
                        if attachment.file_name == file_name_to_attach:
                            attachment_already_found = True
                            break
                    if attachment_already_found:
                        continue
                attachments_list_with_attach_command.append(
                    add_json_line("--attach-file")
                )
                attachments_list_with_attach_command.append(
                    add_json_line(check_for_system_backslash_path(file_to_attach))
                )
            self.attachments_attach_command = "".join(
                attachments_list_with_attach_command
            )

    def setup_chapter_options(self):
        if GlobalSetting.CHAPTER_ENABLED:
            if self.job.chapter_found:
                if self.job.chapter_delay != 0.0:
                    self.chapter_attach_command += add_json_line(
                        "--chapter-sync"
                    ) + add_json_line(
                        str(round(1000 * float(self.job.chapter_delay)))
                    )
                self.chapter_attach_command += add_json_line("--chapters") + add_json_line(
                    check_for_system_backslash_path(self.job.chapter_name_absolute)
                )
            elif GlobalSetting.CHAPTER_DISCARD_OLD:
                self.discard_old_attachments_command += add_json_line("--no-chapters")

    def setup_video_default_duration_fps_command(self):
        if GlobalSetting.VIDEO_DEFAULT_DURATION_FPS not in ["", "Default"]:
            self.video_default_duration_fps_command = add_json_line(
                "--default-duration"
            ) + add_json_line("0:" + GlobalSetting.VIDEO_DEFAULT_DURATION_FPS)

    def setup_file_title_command(self):
        self.file_title_command = build_mkvmerge_file_title_command(
            GlobalSetting.MUX_SETTING_FILE_TITLE_SOURCE,
            GlobalSetting.MUX_SETTING_FILE_TITLE_CUSTOM_TEXT,
            self.job.video_name,
        )

    def setup_video_track_order(self):
        if GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_REORDER_ACTIVATED:
            for bulk_track in sorted(
                GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING.values(),
                key=operator.attrgetter("order"),
            ):
                if not bulk_track.is_enabled:
                    continue
                for video_track in self.videos_track_json_info:
                    if video_track.id == bulk_track.id:
                        self.track_order_line += "0:" + str(video_track.id) + ","
                        break
        else:
            for video in self.videos_track_json_info:
                self.track_order_line += "0:" + str(video.id) + ","

    def setup_old_video_tracks_options(self):
        old_video_command_list = []
        if GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_MODIFIED_ACTIVATED:
            for track_id in GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING.keys():
                bulk_track = GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING[track_id]
                original_track = (
                    GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING_ORIGINAL.get(
                        track_id
                    )
                )
                if not bulk_track.is_enabled:
                    continue
                found = False
                for video_track in self.videos_track_json_info:
                    if video_track.id == bulk_track.id:
                        found = True
                        break
                if not found:
                    continue
                # add video language
                if is_old_track_language_changed(bulk_track, original_track):
                    old_video_command_list.append(add_json_line("--language"))
                    old_video_command_list.append(
                        add_json_line(
                            f"{track_id}:"
                            + resolve_old_track_language_code(bulk_track)
                        )
                    )
                # add video track name
                if is_old_track_name_changed(bulk_track, original_track):
                    old_video_command_list.append(add_json_line("--track-name"))
                    old_video_command_list.append(
                        add_json_line(f"{track_id}:" + bulk_track.track_name)
                    )
                # add video set default
                if bulk_track.is_default == 2 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_default, original_track.is_default
                    )
                ):
                    old_video_command_list.append(add_json_line("--default-track-flag"))
                    old_video_command_list.append(add_json_line(f"{track_id}:yes"))
                elif bulk_track.is_default == 0 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_default, original_track.is_default
                    )
                ):
                    old_video_command_list.append(add_json_line("--default-track-flag"))
                    old_video_command_list.append(add_json_line(f"{track_id}:no"))
                # add video set forced
                if bulk_track.is_forced == 2 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_forced, original_track.is_forced
                    )
                ):
                    old_video_command_list.append(add_json_line("--forced-display-flag"))
                    old_video_command_list.append(add_json_line(f"{track_id}:yes"))
                elif bulk_track.is_forced == 0 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_forced, original_track.is_forced
                    )
                ):
                    old_video_command_list.append(add_json_line("--forced-display-flag"))
                    old_video_command_list.append(add_json_line(f"{track_id}:no"))
            self.old_video_append_command = "".join(old_video_command_list)

    def setup_old_subtitle_tracks_options(self):
        old_subtitle_command_list = []
        replace_tids = {
            str(tid)
            for tid in getattr(self.job, "subtitle_replace_old_tid", [])
            if tid
        }
        if GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_MODIFIED_ACTIVATED:
            for track_id in GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.keys():
                if str(track_id) in replace_tids:
                    continue
                bulk_track = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING[
                    track_id
                ]
                original_track = (
                    GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING_ORIGINAL.get(
                        track_id
                    )
                )
                if not bulk_track.is_enabled:
                    continue
                found = False
                for subtitle_track in self.subtitles_track_json_info:
                    if subtitle_track.id == bulk_track.id:
                        found = True
                        break
                if not found:
                    continue
                # add subtitle language
                if is_old_track_language_changed(bulk_track, original_track):
                    old_subtitle_command_list.append(add_json_line("--language"))
                    old_subtitle_command_list.append(
                        add_json_line(
                            f"{track_id}:"
                            + resolve_old_track_language_code(bulk_track)
                        )
                    )
                # add subtitle track name
                if is_old_track_name_changed(bulk_track, original_track):
                    old_subtitle_command_list.append(add_json_line("--track-name"))
                    old_subtitle_command_list.append(
                        add_json_line(f"{track_id}:" + bulk_track.track_name)
                    )
                # add subtitle set default
                if bulk_track.is_default == 2 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_default, original_track.is_default
                    )
                ):
                    old_subtitle_command_list.append(
                        add_json_line("--default-track-flag")
                    )
                    old_subtitle_command_list.append(add_json_line(f"{track_id}:yes"))
                elif bulk_track.is_default == 0 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_default, original_track.is_default
                    )
                ):
                    old_subtitle_command_list.append(
                        add_json_line("--default-track-flag")
                    )
                    old_subtitle_command_list.append(add_json_line(f"{track_id}:no"))
                # add subtitle set forced
                if bulk_track.is_forced == 2 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_forced, original_track.is_forced
                    )
                ):
                    old_subtitle_command_list.append(
                        add_json_line("--forced-display-flag")
                    )
                    old_subtitle_command_list.append(add_json_line(f"{track_id}:yes"))
                elif bulk_track.is_forced == 0 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_forced, original_track.is_forced
                    )
                ):
                    old_subtitle_command_list.append(
                        add_json_line("--forced-display-flag")
                    )
                    old_subtitle_command_list.append(add_json_line(f"{track_id}:no"))
                if is_old_track_delay_changed(bulk_track, original_track):
                    delay_ms = round(old_track_delay_seconds(bulk_track) * 1000)
                    if delay_ms != 0:
                        old_subtitle_command_list.append(add_json_line("--sync"))
                        old_subtitle_command_list.append(
                            add_json_line(f"{track_id}:{delay_ms}")
                        )
            self.old_subtitle_append_command = "".join(old_subtitle_command_list)

    def setup_new_subtitle_tracks_options(self):
        if GlobalSetting.SUBTITLE_ENABLED:
            subtitle_command_list = []
            if self.job.subtitle_found:
                for i in range(len(self.job.subtitle_name_absolute)):
                    # add subtitle language
                    subtitle_command_list.append(add_json_line("--language"))
                    subtitle_command_list.append(
                        add_json_line(
                            "0:" + ISO_639_2_LANGUAGES[self.job.subtitle_language[i]]
                        )
                    )
                    # add subtitle track name
                    if self.job.subtitle_track_name != "":
                        subtitle_command_list.append(add_json_line("--track-name"))
                        subtitle_command_list.append(
                            add_json_line("0:" + self.job.subtitle_track_name[i])
                        )
                    # add subtitle set default
                    if self.job.subtitle_set_default[i]:
                        subtitle_command_list.append(add_json_line("--default-track"))
                        subtitle_command_list.append(add_json_line("0:yes"))
                        self.make_other_subtitle_not_default()
                    else:
                        subtitle_command_list.append(add_json_line("--default-track"))
                        subtitle_command_list.append(add_json_line("0:no"))
                    # add subtitle set forced
                    if self.job.subtitle_set_forced[i]:
                        subtitle_command_list.append(add_json_line("--forced-track"))
                        subtitle_command_list.append(add_json_line("0:yes"))
                        self.make_other_subtitle_not_forced()
                    else:
                        subtitle_command_list.append(add_json_line("--forced-track"))
                        subtitle_command_list.append(add_json_line("0:no"))
                    # add subtitle delay
                    subtitle_delay_in_millisecond = round(
                        1000 * float(self.job.subtitle_delay[i])
                    )
                    subtitle_command_list.append(add_json_line("--sync"))
                    subtitle_command_list.append(
                        add_json_line("0:" + str(subtitle_delay_in_millisecond))
                    )
                    # add subtitle file
                    subtitle_command_list.append(add_json_line("("))
                    subtitle_command_list.append(
                        add_json_line(
                            check_for_system_backslash_path(
                                self.job.subtitle_name_absolute[i]
                            )
                        )
                    )
                    subtitle_command_list.append(add_json_line(")"))
                self.new_subtitle_append_command = "".join(subtitle_command_list)

    def setup_subtitle_track_order(self):
        replace_map = {}
        for position, tid in enumerate(
            getattr(self.job, "subtitle_replace_old_tid", [])
        ):
            if tid:
                replace_map[str(tid)] = position
        if replace_map and self.job.subtitle_found:
            self._setup_subtitle_track_order_with_replacement(replace_map)
            return
        if GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_REORDER_ACTIVATED:
            later_subtitle_tracks = ""
            for i in range(len(self.job.subtitle_name_absolute)):
                if self.job.subtitle_set_at_top[i] == 0:
                    self.track_order_line += str(self.current_track_index) + ":0,"
                else:
                    later_subtitle_tracks += str(self.current_track_index) + ":0,"
                self.current_track_index += 1
            for bulk_track in sorted(
                GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.values(),
                key=operator.attrgetter("order"),
            ):
                if not bulk_track.is_enabled:
                    continue
                for subtitle_track in self.subtitles_track_json_info:
                    if subtitle_track.id == bulk_track.id:
                        self.track_order_line += "0:" + str(subtitle_track.id) + ","
                        break
            self.track_order_line += later_subtitle_tracks
        else:
            tracks_order_list = []
            for i in range(len(self.job.subtitle_name_absolute)):
                if self.job.subtitle_set_at_top[i] != -1:
                    tracks_order_list.append(
                        (
                            self.job.subtitle_set_at_top[i],
                            False,
                            int(i),
                            str(self.current_track_index) + ":0,",
                        )
                    )
                else:
                    tracks_order_list.append(
                        (555, True, i, str(self.current_track_index) + ":0,")
                    )
                self.current_track_index += 1
            order_id = 0
            for bulk_track in sorted(
                GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.values(),
                key=operator.attrgetter("order"),
            ):
                if not bulk_track.is_enabled:
                    continue
                for subtitle_track in self.subtitles_track_json_info:
                    if subtitle_track.id == bulk_track.id:
                        tracks_order_list.append(
                            (
                                order_id,
                                True,
                                int(subtitle_track.id),
                                "0:" + str(subtitle_track.id) + ",",
                            )
                        )
                        order_id += 1
                        break
            tracks_order_list.sort()
            for track_order in tracks_order_list:
                self.track_order_line += track_order[3]

    def _new_subtitle_file_id(self, position: int) -> int:
        audio_count = len(self.job.audio_name_absolute) if self.job.audio_found else 0
        return 1 + audio_count + position

    def _setup_subtitle_track_order_with_replacement(self, replace_map: dict):
        """Place each replacement exactly where its old TID was.

        Walk order follows Modify Old Tracks reorder when active,
        file order otherwise. Non-replaced new files are appended at
        the end (subtitle_set_at_top is ignored in replacement mode).
        A replaced TID missing from this file is logged and appended
        as well (validated at queue build, so this is a last-resort
        guard, never silent).
        """
        replace_tids = set(replace_map.keys())
        keep_set = set(self._replace_keep_ids(replace_tids))
        file_ids = [str(track.id) for track in self.subtitles_track_json_info]
        if GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_REORDER_ACTIVATED:
            ordered_old_ids = [
                str(track.id)
                for track in sorted(
                    GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.values(),
                    key=operator.attrgetter("order"),
                )
                if str(track.id) in file_ids
            ]
            ordered_old_ids += [tid for tid in file_ids if tid not in ordered_old_ids]
        else:
            ordered_old_ids = file_ids
        for old_id in ordered_old_ids:
            if old_id in replace_map:
                new_fid = self._new_subtitle_file_id(replace_map[old_id])
                self.track_order_line += f"{new_fid}:0,"
            elif old_id in keep_set:
                bulk = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.get(
                    old_id
                )
                if bulk is not None and not bulk.is_enabled:
                    continue
                self.track_order_line += f"0:{old_id},"
        replaced_positions = set(replace_map.values())
        for position in range(len(self.job.subtitle_name_absolute)):
            if position in replaced_positions:
                continue
            new_fid = self._new_subtitle_file_id(position)
            self.track_order_line += f"{new_fid}:0,"
        for old_tid, position in replace_map.items():
            if old_tid not in file_ids:
                logging.warning(
                    "Replace TID %s not in %s, appended at end.",
                    old_tid,
                    self.job.video_name,
                )
                new_fid = self._new_subtitle_file_id(position)
                self.track_order_line += f"{new_fid}:0,"
        self.current_track_index = self._new_subtitle_file_id(
            len(self.job.subtitle_name_absolute)
        )

    def setup_old_audio_tracks_options(self):
        old_audio_command_list = []
        if GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_MODIFIED_ACTIVATED:
            for track_id in GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING.keys():
                bulk_track = GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING[track_id]
                original_track = (
                    GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING_ORIGINAL.get(
                        track_id
                    )
                )
                if not bulk_track.is_enabled:
                    continue
                found = False
                for audio_track in self.audios_track_json_info:
                    if audio_track.id == bulk_track.id:
                        found = True
                        break
                if not found:
                    continue
                # add audio language
                if is_old_track_language_changed(bulk_track, original_track):
                    old_audio_command_list.append(add_json_line("--language"))
                    old_audio_command_list.append(
                        add_json_line(
                            f"{track_id}:"
                            + resolve_old_track_language_code(bulk_track)
                        )
                    )
                # add audio track name
                if is_old_track_name_changed(bulk_track, original_track):
                    old_audio_command_list.append(add_json_line("--track-name"))
                    old_audio_command_list.append(
                        add_json_line(f"{track_id}:" + bulk_track.track_name)
                    )
                # add audio set default
                if bulk_track.is_default == 2 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_default, original_track.is_default
                    )
                ):
                    old_audio_command_list.append(add_json_line("--default-track-flag"))
                    old_audio_command_list.append(add_json_line(f"{track_id}:yes"))
                elif bulk_track.is_default == 0 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_default, original_track.is_default
                    )
                ):
                    old_audio_command_list.append(add_json_line("--default-track-flag"))
                    old_audio_command_list.append(add_json_line(f"{track_id}:no"))
                # add audio set forced
                if bulk_track.is_forced == 2 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_forced, original_track.is_forced
                    )
                ):
                    old_audio_command_list.append(add_json_line("--forced-display-flag"))
                    old_audio_command_list.append(add_json_line(f"{track_id}:yes"))
                elif bulk_track.is_forced == 0 and (
                    original_track is None
                    or is_old_track_flag_changed(
                        bulk_track.is_forced, original_track.is_forced
                    )
                ):
                    old_audio_command_list.append(add_json_line("--forced-display-flag"))
                    old_audio_command_list.append(add_json_line(f"{track_id}:no"))
                if is_old_track_delay_changed(bulk_track, original_track):
                    delay_ms = round(old_track_delay_seconds(bulk_track) * 1000)
                    if delay_ms != 0:
                        old_audio_command_list.append(add_json_line("--sync"))
                        old_audio_command_list.append(
                            add_json_line(f"{track_id}:{delay_ms}")
                        )
            self.old_audio_append_command = "".join(old_audio_command_list)

    def setup_new_audio_tracks_options(self):
        if GlobalSetting.AUDIO_ENABLED:
            audio_command_list = []
            if self.job.audio_found:
                for i in range(len(self.job.audio_name_absolute)):
                    # add audio language
                    audio_command_list.append(add_json_line("--language"))
                    audio_command_list.append(
                        add_json_line(
                            "0:" + ISO_639_2_LANGUAGES[self.job.audio_language[i]]
                        )
                    )
                    # add audio track name
                    if self.job.audio_track_name != "":
                        audio_command_list.append(add_json_line("--track-name"))
                        audio_command_list.append(
                            add_json_line("0:" + self.job.audio_track_name[i])
                        )
                    # add audio set default
                    if self.job.audio_set_default[i]:
                        audio_command_list.append(add_json_line("--default-track"))
                        audio_command_list.append(add_json_line("0:yes"))
                        self.make_other_audio_not_default()
                    else:
                        audio_command_list.append(add_json_line("--default-track"))
                        audio_command_list.append(add_json_line("0:no"))
                    # add audio set forced
                    if self.job.audio_set_forced[i]:
                        audio_command_list.append(add_json_line("--forced-track"))
                        audio_command_list.append(add_json_line("0:yes"))
                        self.make_other_audio_not_forced()
                    else:
                        audio_command_list.append(add_json_line("--forced-track"))
                        audio_command_list.append(add_json_line("0:no"))
                    # add audio original language flag
                    audio_command_list.append(add_json_line("--original-flag"))
                    if self.job.audio_set_original_language[i]:
                        audio_command_list.append(add_json_line("0:yes"))
                    else:
                        audio_command_list.append(add_json_line("0:no"))
                    # add audio delay
                    audio_delay_in_millisecond = round(
                        1000 * float(self.job.audio_delay[i])
                    )
                    audio_command_list.append(add_json_line("--sync"))
                    audio_command_list.append(
                        add_json_line("0:" + str(audio_delay_in_millisecond))
                    )
                    # add audio file
                    audio_command_list.append(add_json_line("("))
                    audio_command_list.append(
                        add_json_line(
                            check_for_system_backslash_path(
                                self.job.audio_name_absolute[i]
                            )
                        )
                    )
                    audio_command_list.append(add_json_line(")"))
                self.new_audio_append_command = "".join(audio_command_list)

    def setup_audio_track_order(self):
        if GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_REORDER_ACTIVATED:
            later_audio_tracks = ""
            for i in range(len(self.job.audio_name_absolute)):
                if self.job.audio_set_at_top[i] == 0:
                    self.track_order_line += str(self.current_track_index) + ":0,"
                else:
                    later_audio_tracks += str(self.current_track_index) + ":0,"
                self.current_track_index += 1
            for bulk_track in sorted(
                GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING.values(),
                key=operator.attrgetter("order"),
            ):
                if not bulk_track.is_enabled:
                    continue
                for audio_track in self.audios_track_json_info:
                    if audio_track.id == bulk_track.id:
                        self.track_order_line += "0:" + str(audio_track.id) + ","
                        break
            self.track_order_line += later_audio_tracks
        else:
            tracks_order_list = []
            for i in range(len(self.job.audio_name_absolute)):
                if self.job.audio_set_at_top[i] != -1:
                    tracks_order_list.append(
                        (
                            self.job.audio_set_at_top[i],
                            False,
                            int(i),
                            str(self.current_track_index) + ":0,",
                        )
                    )
                else:
                    tracks_order_list.append(
                        (555, True, i, str(self.current_track_index) + ":0,")
                    )
                self.current_track_index += 1
            order_id = 0
            for bulk_track in sorted(
                GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING.values(),
                key=operator.attrgetter("order"),
            ):
                if not bulk_track.is_enabled:
                    continue
                for audio_track in self.audios_track_json_info:
                    if audio_track.id == bulk_track.id:
                        tracks_order_list.append(
                            (
                                order_id,
                                True,
                                int(audio_track.id),
                                "0:" + str(audio_track.id) + ",",
                            )
                        )
                        order_id += 1
                        break
            tracks_order_list.sort()
            for track_order in tracks_order_list:
                self.track_order_line += track_order[3]

    def make_other_subtitle_not_default(self):
        change_default_subtitle_commands_list = []
        for track in self.subtitles_track_json_info:
            change_default_subtitle_commands_list.append(add_json_line("--default-track"))
            change_default_subtitle_commands_list.append(add_json_line(track.id + ":no"))
        self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
            change_default_subtitle_commands_list
        )

    def make_other_subtitle_not_forced(self):
        change_forced_subtitle_commands_list = []
        for track in self.subtitles_track_json_info:
            change_forced_subtitle_commands_list.append(add_json_line("--forced-track"))
            change_forced_subtitle_commands_list.append(add_json_line(track.id + ":no"))
        self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
            change_forced_subtitle_commands_list
        )

    def make_other_audio_not_forced(self):
        change_forced_audio_commands_list = []
        for track in self.audios_track_json_info:
            change_forced_audio_commands_list.append(add_json_line("--forced-track"))
            change_forced_audio_commands_list.append(add_json_line(track.id + ":no"))
        self.change_default_forced_audio_track_setting_source_video_command += "".join(
            change_forced_audio_commands_list
        )

    def make_other_audio_not_default(self):
        change_default_audio_commands_list = []
        for track in self.audios_track_json_info:
            change_default_audio_commands_list.append(add_json_line("--default-track"))
            change_default_audio_commands_list.append(add_json_line(track.id + ":no"))
        self.change_default_forced_audio_track_setting_source_video_command += "".join(
            change_default_audio_commands_list
        )

    def setup_which_old_videos_to_keep(self):
        if GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_DELETED_ACTIVATED:
            only_keep_those_video_list = []
            for track_id in GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING.keys():
                bulk_track = GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_BULK_SETTING[track_id]
                if bulk_track.is_enabled:
                    found = False
                    for video_track in self.videos_track_json_info:
                        if video_track.id == bulk_track.id:
                            found = True
                            break
                    if not found:
                        continue
                    only_keep_those_video_list.append(bulk_track.id)
            if len(only_keep_those_video_list) > 0:
                self.specify_video_track_source_video_command = add_json_line(
                    "--video-tracks"
                )
                self.specify_video_track_source_video_command += add_json_line(
                    ",".join(only_keep_those_video_list)
                )
            else:
                self.specify_video_track_source_video_command = add_json_line(
                    "--no-video"
                )

    def _matches_only_keep_subtitle(self, track) -> bool:
        ids_list = GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_IDS
        names_list = GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_NAMES
        langs_list = GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_LANGUAGES
        if not ids_list and not names_list and not langs_list:
            return False
        for entry in ids_list:
            try:
                number = str(int(str(entry).split()[-1]))
            except (ValueError, IndexError):
                logging.warning("Ignoring malformed keep-list entry: %s", entry)
                continue
            if number == str(track.id):
                return True
        if track.track_name in names_list:
            return True
        for language in langs_list:
            want = language_display_to_code(language, fallback_raw=str(language))
            for track_code in (
                track.language,
                getattr(track, "language_code", ""),
            ):
                if not track_code:
                    continue
                if language_codes_match(track_code, want):
                    return True
                # mkvmerge matches on the base subtag (es-419 counts as spa).
                base_track = str(track_code).lower().split("-")[0]
                base_want = str(want).lower().split("-")[0]
                if language_codes_match(base_track, base_want):
                    return True
        return False

    def _replace_keep_ids(self, replace_tids: set) -> list:
        keep = []
        for track in self.subtitles_track_json_info:
            if str(track.id) in replace_tids:
                continue
            if GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_ENABLED:
                if not self._matches_only_keep_subtitle(track):
                    continue
            elif GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_DELETED_ACTIVATED:
                bulk = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.get(
                    track.id
                )
                if bulk is None or not bulk.is_enabled:
                    continue
            # else: no global modes, keep everything except replaced
            # (mirrors the implicit keep-all of the untouched path).
            keep.append(str(track.id))
        return keep

    def _setup_replace_keep_subtitles(self, replace_tids: set):
        keep_ids = self._replace_keep_ids(replace_tids)
        if keep_ids:
            self.specify_subtitle_track_source_video_command = add_json_line(
                "--subtitle-tracks"
            )
            self.specify_subtitle_track_source_video_command += add_json_line(
                ",".join(keep_ids)
            )
        else:
            self.specify_subtitle_track_source_video_command = add_json_line(
                "--no-subtitles"
            )

    def setup_which_old_subtitles_to_keep(self):
        replace_tids = {
            str(tid)
            for tid in getattr(self.job, "subtitle_replace_old_tid", [])
            if tid
        }
        if replace_tids:
            self._setup_replace_keep_subtitles(replace_tids)
            return
        if GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_ENABLED:
            if (
                len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_LANGUAGES)
                == 0
                and len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_IDS)
                == 0
                and len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_NAMES)
                == 0
            ):
                self.specify_subtitle_track_source_video_command = add_json_line(
                    "--no-subtitles"
                )
            else:
                only_keep_those_subtitle_list = (
                    GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_IDS.copy()
                )
                for (
                    track_name
                ) in GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_NAMES:
                    for my_subtitle_track in self.subtitles_track_json_info:
                        if my_subtitle_track.track_name == track_name:
                            only_keep_those_subtitle_list.append(my_subtitle_track.id)
                for (
                    language
                ) in GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_SUBTITLES_TRACKS_LANGUAGES:
                    only_keep_those_subtitle_list.append(
                        language_display_to_code(language, fallback_raw=language)
                    )
                only_keep_those_subtitle_list = list(
                    dict.fromkeys(only_keep_those_subtitle_list)
                )
                if len(only_keep_those_subtitle_list) > 0:
                    self.specify_subtitle_track_source_video_command = add_json_line(
                        "--subtitle-tracks"
                    )
                    self.specify_subtitle_track_source_video_command += add_json_line(
                        ",".join(only_keep_those_subtitle_list)
                    )
                else:
                    self.specify_subtitle_track_source_video_command = add_json_line(
                        "--no-subtitles"
                    )
        elif GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_DELETED_ACTIVATED:
            only_keep_those_subtitle_list = []
            for track_id in GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING.keys():
                bulk_track = GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_BULK_SETTING[
                    track_id
                ]
                if bulk_track.is_enabled:
                    found = False
                    for subtitle_track in self.subtitles_track_json_info:
                        if subtitle_track.id == bulk_track.id:
                            found = True
                            break
                    if not found:
                        continue
                    only_keep_those_subtitle_list.append(bulk_track.id)
            if len(only_keep_those_subtitle_list) > 0:
                self.specify_subtitle_track_source_video_command = add_json_line(
                    "--subtitle-tracks"
                )
                self.specify_subtitle_track_source_video_command += add_json_line(
                    ",".join(only_keep_those_subtitle_list)
                )
            else:
                self.specify_subtitle_track_source_video_command = add_json_line(
                    "--no-subtitles"
                )

    def setup_which_old_audios_to_keep(self):
        if GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_ENABLED:
            if (
                len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_LANGUAGES)
                == 0
                and len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_IDS) == 0
                and len(GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_NAMES)
                == 0
            ):
                self.specify_audio_track_source_video_command = add_json_line(
                    "--no-audio"
                )
            else:
                only_keep_those_audios_list = (
                    GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_IDS.copy()
                )
                for (
                    track_name
                ) in GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_NAMES:
                    for my_audio_track in self.audios_track_json_info:
                        if my_audio_track.track_name == track_name:
                            only_keep_those_audios_list.append(my_audio_track.id)
                for (
                    audio
                ) in GlobalSetting.MUX_SETTING_ONLY_KEEP_THOSE_AUDIOS_TRACKS_LANGUAGES:
                    only_keep_those_audios_list.append(
                        language_display_to_code(audio, fallback_raw=audio)
                    )
                only_keep_those_audios_list = list(
                    dict.fromkeys(only_keep_those_audios_list)
                )
                if len(only_keep_those_audios_list) > 0:
                    self.specify_audio_track_source_video_command = add_json_line(
                        "--audio-tracks"
                    )
                    self.specify_audio_track_source_video_command += add_json_line(
                        ",".join(only_keep_those_audios_list)
                    )
                else:
                    self.specify_audio_track_source_video_command = add_json_line(
                        "--no-audio"
                    )
        elif GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_DELETED_ACTIVATED:
            only_keep_those_audios_list = []
            for track_id in GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING.keys():
                bulk_track = GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_BULK_SETTING[track_id]
                if bulk_track.is_enabled:
                    found = False
                    for audio_track in self.audios_track_json_info:
                        if audio_track.id == bulk_track.id:
                            found = True
                            break
                    if not found:
                        continue
                    only_keep_those_audios_list.append(bulk_track.id)
            if len(only_keep_those_audios_list) > 0:
                self.specify_audio_track_source_video_command = add_json_line(
                    "--audio-tracks"
                )
                self.specify_audio_track_source_video_command += add_json_line(
                    ",".join(only_keep_those_audios_list)
                )
            else:
                self.specify_audio_track_source_video_command = add_json_line(
                    "--no-audio"
                )

    def make_this_subtitle_default_forced(self):
        if GlobalSetting.MUX_SETTING_MAKE_THIS_SUBTITLE_DEFAULT_SEMI_ENABLED:
            subtitle_track = GlobalSetting.MUX_SETTING_MAKE_THIS_SUBTITLE_DEFAULT_TRACK
            if not subtitle_track.isspace():
                change_default_subtitle_commands_list = []
                if subtitle_track == "":
                    for subtitle in self.subtitles_track_json_info:
                        change_default_subtitle_commands_list.append(
                            add_json_line("--default-track")
                        )
                        change_default_subtitle_commands_list.append(
                            add_json_line(subtitle.id + ":no")
                        )
                    self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
                        change_default_subtitle_commands_list
                    )
                else:
                    track_type, track_value = check_type_of_track_chosen(subtitle_track)
                    subtitle_track_id = ""
                    if track_type == "id":
                        subtitle_track_id = delete_trailing_zero_string(track_value)
                        found_subtitle_with_this_id = False
                        for subtitle in self.subtitles_track_json_info:
                            if subtitle.id == subtitle_track_id:
                                found_subtitle_with_this_id = True
                                break
                        if not found_subtitle_with_this_id:
                            subtitle_track_id = ""
                    elif track_type == "lang":
                        subtitle_track_language = language_display_to_code(
                            track_value, fallback_raw=track_value
                        )
                        for subtitle in self.subtitles_track_json_info:
                            if track_language_matches(subtitle, subtitle_track_language):
                                subtitle_track_id = subtitle.id
                                break
                    elif track_type == "name":
                        for subtitle in self.subtitles_track_json_info:
                            if subtitle.track_name == track_value:
                                subtitle_track_id = subtitle.id
                                break
                    if subtitle_track_id != "":
                        change_default_subtitle_commands_list.append(
                            add_json_line("--default-track")
                        )
                        change_default_subtitle_commands_list.append(
                            add_json_line(subtitle_track_id + ":yes")
                        )
                        for subtitle in self.subtitles_track_json_info:
                            if subtitle.id != subtitle_track_id:
                                change_default_subtitle_commands_list.append(
                                    add_json_line("--default-track")
                                )
                                change_default_subtitle_commands_list.append(
                                    add_json_line(subtitle.id + ":no")
                                )
                        self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
                            change_default_subtitle_commands_list
                        )

        elif GlobalSetting.MUX_SETTING_MAKE_THIS_SUBTITLE_DEFAULT_FULL_ENABLED:
            subtitle_track = GlobalSetting.MUX_SETTING_MAKE_THIS_SUBTITLE_DEFAULT_TRACK
            if not subtitle_track.isspace():
                change_default_subtitle_commands_list = []
                if subtitle_track == "":
                    for subtitle in self.subtitles_track_json_info:
                        change_default_subtitle_commands_list.append(
                            add_json_line("--default-track")
                        )
                        change_default_subtitle_commands_list.append(
                            add_json_line(subtitle.id + ":no")
                        )
                        change_default_subtitle_commands_list.append(
                            add_json_line("--forced-track")
                        )
                        change_default_subtitle_commands_list.append(
                            add_json_line(subtitle.id + ":no")
                        )
                    self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
                        change_default_subtitle_commands_list
                    )
                else:
                    track_type, track_value = check_type_of_track_chosen(subtitle_track)
                    change_default_subtitle_commands_list = []
                    subtitle_track_id = ""
                    if track_type == "id":
                        subtitle_track_id = delete_trailing_zero_string(track_value)
                        found_subtitle_with_this_id = False
                        for subtitle in self.subtitles_track_json_info:
                            if subtitle.id == subtitle_track_id:
                                found_subtitle_with_this_id = True
                                break
                        if found_subtitle_with_this_id:
                            change_default_subtitle_commands_list.append(
                                add_json_line("--default-track")
                            )
                            change_default_subtitle_commands_list.append(
                                add_json_line(subtitle_track_id + ":yes")
                            )
                            change_default_subtitle_commands_list.append(
                                add_json_line("--forced-track")
                            )
                            change_default_subtitle_commands_list.append(
                                add_json_line(subtitle_track_id + ":yes")
                            )
                            for subtitle in self.subtitles_track_json_info:
                                if subtitle.id != subtitle_track_id:
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle.id + ":no")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle.id + ":no")
                                    )

                            self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
                                change_default_subtitle_commands_list
                            )
                    elif track_type == "lang":
                        subtitle_track_language = language_display_to_code(
                            track_value, fallback_raw=track_value
                        )
                        found_subtitle_with_this_language = False
                        for subtitle in self.subtitles_track_json_info:
                            if track_language_matches(
                                subtitle, subtitle_track_language
                            ):
                                found_subtitle_with_this_language = True
                                break
                        if found_subtitle_with_this_language:
                            for subtitle in self.subtitles_track_json_info:
                                if (
                                    track_language_matches(
                                        subtitle, subtitle_track_language
                                    )
                                    and subtitle_track_id == ""
                                ):
                                    subtitle_track_id = subtitle.id
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle_track_id + ":yes")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle_track_id + ":yes")
                                    )
                                else:
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle.id + ":no")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle.id + ":no")
                                    )
                            self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
                                change_default_subtitle_commands_list
                            )
                    elif track_type == "name":
                        found_subtitle_with_this_track_name = False
                        for subtitle in self.subtitles_track_json_info:
                            if subtitle.track_name == track_value:
                                found_subtitle_with_this_track_name = True
                                break
                        if found_subtitle_with_this_track_name:
                            for subtitle in self.subtitles_track_json_info:
                                if (
                                    subtitle.track_name == track_value
                                    and subtitle_track_id == ""
                                ):
                                    subtitle_track_id = subtitle.id
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle_track_id + ":yes")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle_track_id + ":yes")
                                    )
                                else:
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle.id + ":no")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_subtitle_commands_list.append(
                                        add_json_line(subtitle.id + ":no")
                                    )
                            self.change_default_forced_subtitle_track_setting_source_video_command += "".join(
                                change_default_subtitle_commands_list
                            )

    def make_this_audio_default_forced(self):
        if GlobalSetting.MUX_SETTING_MAKE_THIS_AUDIO_DEFAULT_SEMI_ENABLED:
            audio_track = GlobalSetting.MUX_SETTING_MAKE_THIS_AUDIO_DEFAULT_TRACK
            if not audio_track.isspace():
                change_default_audio_commands_list = []
                if audio_track == "":
                    for audio in self.audios_track_json_info:
                        change_default_audio_commands_list.append(
                            add_json_line("--default-track")
                        )
                        change_default_audio_commands_list.append(
                            add_json_line(audio.id + ":no")
                        )
                    self.change_default_forced_audio_track_setting_source_video_command += "".join(
                        change_default_audio_commands_list
                    )
                else:
                    track_type, track_value = check_type_of_track_chosen(audio_track)
                    audio_track_id = ""
                    if track_type == "id":
                        audio_track_id = delete_trailing_zero_string(track_value)
                        found_audio_with_this_id = False
                        for audio in self.audios_track_json_info:
                            if audio.id == audio_track_id:
                                found_audio_with_this_id = True
                                break
                        if not found_audio_with_this_id:
                            audio_track_id = ""
                    elif track_type == "lang":
                        audio_track_language = language_display_to_code(
                            track_value, fallback_raw=track_value
                        )
                        for audio in self.audios_track_json_info:
                            if track_language_matches(audio, audio_track_language):
                                audio_track_id = audio.id
                                break
                    elif track_type == "name":
                        for audio in self.audios_track_json_info:
                            if audio.track_name == track_value:
                                audio_track_id = audio.id
                                break
                    if audio_track_id != "":
                        change_default_audio_commands_list.append(
                            add_json_line("--default-track")
                        )
                        change_default_audio_commands_list.append(
                            add_json_line(audio_track_id + ":yes")
                        )
                        for audio in self.audios_track_json_info:
                            if audio.id != audio_track_id:
                                change_default_audio_commands_list.append(
                                    add_json_line("--default-track")
                                )
                                change_default_audio_commands_list.append(
                                    add_json_line(audio.id + ":no")
                                )
                        self.change_default_forced_audio_track_setting_source_video_command += "".join(
                            change_default_audio_commands_list
                        )

        elif GlobalSetting.MUX_SETTING_MAKE_THIS_AUDIO_DEFAULT_FULL_ENABLED:
            audio_track = GlobalSetting.MUX_SETTING_MAKE_THIS_AUDIO_DEFAULT_TRACK
            if not audio_track.isspace():
                change_default_audio_commands_list = []
                if audio_track == "":
                    for audio in self.audios_track_json_info:
                        change_default_audio_commands_list.append(
                            add_json_line("--default-track")
                        )
                        change_default_audio_commands_list.append(
                            add_json_line(audio.id + ":no")
                        )
                        change_default_audio_commands_list.append(
                            add_json_line("--forced-track")
                        )
                        change_default_audio_commands_list.append(
                            add_json_line(audio.id + ":no")
                        )
                    self.change_default_forced_audio_track_setting_source_video_command += "".join(
                        change_default_audio_commands_list
                    )
                else:
                    track_type, track_value = check_type_of_track_chosen(audio_track)
                    audio_track_id = ""
                    if track_type == "id":
                        audio_track_id = delete_trailing_zero_string(track_value)
                        found_audio_with_this_id = False
                        for audio in self.audios_track_json_info:
                            if audio.id == audio_track_id:
                                found_audio_with_this_id = True
                                break
                        if found_audio_with_this_id:
                            change_default_audio_commands_list.append(
                                add_json_line("--default-track")
                            )
                            change_default_audio_commands_list.append(
                                add_json_line(audio_track_id + ":yes")
                            )
                            change_default_audio_commands_list.append(
                                add_json_line("--forced-track")
                            )
                            change_default_audio_commands_list.append(
                                add_json_line(audio_track_id + ":yes")
                            )
                            for audio in self.audios_track_json_info:
                                if audio.id != audio_track_id:
                                    change_default_audio_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio.id + ":no")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio.id + ":no")
                                    )

                            self.change_default_forced_audio_track_setting_source_video_command += "".join(
                                change_default_audio_commands_list
                            )
                    elif track_type == "lang":
                        audio_track_language = language_display_to_code(
                            track_value, fallback_raw=track_value
                        )
                        found_audio_with_this_language = False
                        for audio in self.audios_track_json_info:
                            if track_language_matches(audio, audio_track_language):
                                found_audio_with_this_language = True
                                break
                        if found_audio_with_this_language:
                            for audio in self.audios_track_json_info:
                                if (
                                    track_language_matches(audio, audio_track_language)
                                    and audio_track_id == ""
                                ):
                                    audio_track_id = audio.id
                                    change_default_audio_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio_track_id + ":yes")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio_track_id + ":yes")
                                    )
                                else:
                                    change_default_audio_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio.id + ":no")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio.id + ":no")
                                    )
                            self.change_default_forced_audio_track_setting_source_video_command += "".join(
                                change_default_audio_commands_list
                            )
                    elif track_type == "name":
                        found_audio_with_this_audio = False
                        for audio in self.audios_track_json_info:
                            if audio.track_name == track_value:
                                found_audio_with_this_audio = True
                                break
                        if found_audio_with_this_audio:
                            for audio in self.audios_track_json_info:
                                if (
                                    audio.track_name == track_value
                                    and audio_track_id == ""
                                ):
                                    audio_track_id = audio.id
                                    change_default_audio_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio_track_id + ":yes")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio_track_id + ":yes")
                                    )
                                else:
                                    change_default_audio_commands_list.append(
                                        add_json_line("--default-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio.id + ":no")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line("--forced-track")
                                    )
                                    change_default_audio_commands_list.append(
                                        add_json_line(audio.id + ":no")
                                    )
                            self.change_default_forced_audio_track_setting_source_video_command += "".join(
                                change_default_audio_commands_list
                            )

    # noinspection PyListCreation
    def setup_ui_language(self):
        ui_language_commands_list = []
        ui_language_commands_list.append(add_double_quotation("--ui-language") + ",")
        if sys.platform == "win32":
            ui_language_commands_list.append(add_json_line("en"))
        else:
            ui_language_commands_list.append(add_json_line("en_US"))
        self.ui_language_command = "".join(ui_language_commands_list)

    # noinspection PyListCreation
    def setup_output_video_command(self):
        if GlobalSetting.OVERWRITE_SOURCE_FILES and self.job.has_video:
            folder_path = os.path.dirname(self.job.video_name_absolute)
            output_video_name = Path(
                change_file_extension_to_mkv_with_random_suffix(self.job.video_name)
            )
            output_video_name_absolute = os.path.join(folder_path, output_video_name)
        else:
            folder_path = Path(GlobalSetting.DESTINATION_FOLDER_PATH)
            output_video_name = Path(
                change_file_extension_to_mkv(
                    self.job.video_name,
                    force_mks=not self.job.has_video,
                )
            )
            output_video_name_absolute = os.path.join(folder_path, output_video_name)

        output_video_commands_list = []
        output_video_commands_list.append(add_json_line("--output"))
        output_video_commands_list.append(
            add_json_line(check_for_system_backslash_path(output_video_name_absolute))
        )
        self.output_video_command = "".join(output_video_commands_list)

    # noinspection PyListCreation
    def setup_input_video_command(self):
        if not self.job.has_video:
            # No video source file to append for this job.
            self.input_video_command = ""
            return
        input_video_commands_list = []
        input_video_commands_list.append(add_json_line("("))
        input_video_commands_list.append(
            add_json_line(check_for_system_backslash_path(self.job.video_name_absolute))
        )
        input_video_commands_list.append(add_json_line(")"))
        self.input_video_command = "".join(input_video_commands_list)

    def is_effectively_empty(self) -> bool:
        """True when the job would make mkvmerge say 'Nothing to do'.

        That happens when no new tracks are added and nothing about the
        old ones is changed (no keep/reorder/discard/default/forced,
        no chapters, no attachments, no default duration): only
        ui-language + output + bare input (+ the always-emitted natural
        --track-order, which is a no-op) remain. Launching it wastes a
        run and reports a confusing success, so the caller must refuse
        it with a clear message instead."""
        has_new_content = bool(
            self.new_audio_append_command
            or self.new_subtitle_append_command
            or self.attachments_attach_command
            or self.chapter_attach_command
        )
        reorder_requested = bool(
            GlobalSetting.VIDEO_OLD_TRACKS_VIDEOS_REORDER_ACTIVATED
            or GlobalSetting.VIDEO_OLD_TRACKS_SUBTITLES_REORDER_ACTIVATED
            or GlobalSetting.VIDEO_OLD_TRACKS_AUDIOS_REORDER_ACTIVATED
        )
        # NOTE: track_order_command is excluded on purpose: the setup_*
        # methods always emit the natural order even when no reorder was
        # requested, which is a no-op for mkvmerge, not real work.
        has_old_changes = bool(
            self.old_video_append_command
            or self.old_audio_append_command
            or self.old_subtitle_append_command
            or self.discard_old_attachments_command
            or self.change_default_forced_subtitle_track_setting_source_video_command
            or self.change_default_forced_audio_track_setting_source_video_command
            or self.specify_video_track_source_video_command
            or self.specify_subtitle_track_source_video_command
            or self.specify_audio_track_source_video_command
            or self.video_default_duration_fps_command
            or self.file_title_command
            or (reorder_requested and self.track_order_command)
        )
        return not has_new_content and not has_old_changes

    def setup_final_command(self):
        self.final_command = "["
        self.final_command += "\n"
        self.final_command += self.ui_language_command
        self.final_command += self.output_video_command

        self.final_command += self.discard_old_attachments_command
        self.final_command += self.specify_video_track_source_video_command
        self.final_command += self.specify_subtitle_track_source_video_command
        self.final_command += self.specify_audio_track_source_video_command
        self.final_command += self.old_video_append_command
        self.final_command += self.old_audio_append_command
        self.final_command += self.old_subtitle_append_command
        self.final_command += (
            self.change_default_forced_subtitle_track_setting_source_video_command
        )
        self.final_command += (
            self.change_default_forced_audio_track_setting_source_video_command
        )

        self.final_command += self.video_default_duration_fps_command
        self.final_command += self.file_title_command
        self.final_command += self.input_video_command
        self.final_command += self.new_audio_append_command
        self.final_command += self.new_subtitle_append_command
        self.final_command += self.attachments_attach_command
        self.final_command += self.chapter_attach_command
        self.final_command += self.track_order_command
        self.final_command = self.final_command[:-1]  # delete last ,
        self.final_command += "\n"
        self.final_command += "]"

    def setup_track_order_command(self):
        track_order_command_list = []
        if self.track_order_line != "":
            track_order_line = self.track_order_line[:-1]  # delete last ,
            track_order_command_list.append(add_json_line("--track-order"))
            track_order_command_list.append(add_json_line(track_order_line))
            self.track_order_command = "".join(track_order_command_list)

    def generate_mkvmerge_json_job_file(self):
        job_file_path = GlobalFiles.mkvmergeJsonJobFilePath
        with open(job_file_path, "w+", encoding="UTF-8") as job_file:
            job_file.write(self.final_command)
