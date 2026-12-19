import json
from pathlib import Path

from PySide6.QtWidgets import QWidget

from packages.Startup.FileTitle import (
    FILE_TITLE_KEEP,
    normalize_file_title_custom_text,
    normalize_file_title_source,
)
from packages.Startup.GlobalFiles import SettingJsonInfoFilePath
from packages.Widgets.SingleDefaultPresetsData import SingleDefaultPresetsData


def get_data_from_json(json_data, attribute, default_value):
    try:
        return json_data[attribute]
    except Exception:
        return default_value


def get_names_list_of_presets():
    names_list = []
    for preset in Options.DefaultPresets:
        names_list.append(preset.Preset_Name)
    return names_list


DEFAULT_SUBTITLE_KARAOKE_STYLE_KEYWORDS = [
    "kara",
    "karaoke",
    "romaji",
    "op",
    "ed",
    "song",
    "opening",
    "ending",
    "note",
    "sign",
    "signs",
]
DEFAULT_SUBTITLE_KARAOKE_EFFECT_KEYWORDS = ["karaoke"]


def normalize_keywords_list(keywords) -> list[str]:
    if not isinstance(keywords, list):
        return []
    normalized_keywords = []
    for keyword in keywords:
        keyword_text = str(keyword).strip().lower()
        if keyword_text:
            normalized_keywords.append(keyword_text)
    return normalized_keywords


def parse_keywords_text(text: str) -> list[str]:
    parsed_keywords = []
    for keyword in text.split(","):
        keyword_text = keyword.strip().lower()
        if keyword_text:
            parsed_keywords.append(keyword_text)
    return parsed_keywords


def normalize_track_names_list(names) -> list[str]:
    if not isinstance(names, list):
        return []
    normalized_names = []
    for name in names:
        name_text = str(name).strip()
        if name_text and name_text not in normalized_names:
            normalized_names.append(name_text)
    return normalized_names


class Options(QWidget):
    DefaultPresets = [SingleDefaultPresetsData()]
    CurrentPreset = SingleDefaultPresetsData()
    FavoritePresetId = 0
    Dark_Mode = False
    Interface_Language = "en"
    Remember_Window_Placement = False
    Main_Window_Geometry = {}
    Main_Window_Maximized = False
    Attachment_Expert_Mode_Info_Message_Show = True
    Attachment_Filter_Unused_Fonts = False
    Attachment_Trim_Unused_Glyphs = False
    Attachment_Filter_Embedded_Fonts = False
    Choose_Preset_On_Startup = False
    Update_Check_Enabled = True
    Update_Check_Auto = True
    Update_Skipped_Version = ""
    Update_Check_Tools_Enabled = True
    Update_Tools_Skipped_Version = ""
    Update_Tools_Last_Check = ""
    Compare_Ignore_Format = True
    Compare_Ignore_Whitespace = False
    Compare_Ignore_Numbering = True
    Compare_Tolerance_Ms = 500
    Compare_Show_Codes = False
    Compare_Pair_Identical_Slots = False
    Compare_Fast_Extract = True
    Compare_Cache_Max_Age_Days = 7
    Font_Cache_Max_Age_Days = 2
    CrSubfix_History_Max_Age_Days = 30
    Subtitle_Karaoke_Tag_Filter = True
    Subtitle_Karaoke_Style_Keywords = DEFAULT_SUBTITLE_KARAOKE_STYLE_KEYWORDS.copy()
    Subtitle_Karaoke_Effect_Keywords = DEFAULT_SUBTITLE_KARAOKE_EFFECT_KEYWORDS.copy()
    Subtitle_Favorite_Track_Names = []
    Audio_Favorite_Track_Names = []
    Video_Favorite_Track_Names = []
    File_Title_Source = FILE_TITLE_KEEP
    File_Title_Custom_Text = ""


def save_options():
    default_presets_data = []
    for preset_id in range(len(Options.DefaultPresets)):
        temp_default_preset = {
            "Preset_Name": Options.DefaultPresets[preset_id].Preset_Name,
            "Default_Video_Directory": Options.DefaultPresets[
                preset_id
            ].Default_Video_Directory,
            "Default_Video_Extensions": Options.DefaultPresets[
                preset_id
            ].Default_Video_Extensions,
            "Default_Subtitle_Directory": Options.DefaultPresets[
                preset_id
            ].Default_Subtitle_Directory,
            "Default_Subtitle_Extensions": Options.DefaultPresets[
                preset_id
            ].Default_Subtitle_Extensions,
            "Default_Subtitle_Language": Options.DefaultPresets[
                preset_id
            ].Default_Subtitle_Language,
            "Default_Audio_Directory": Options.DefaultPresets[
                preset_id
            ].Default_Audio_Directory,
            "Default_Audio_Extensions": Options.DefaultPresets[
                preset_id
            ].Default_Audio_Extensions,
            "Default_Audio_Language": Options.DefaultPresets[
                preset_id
            ].Default_Audio_Language,
            "Default_Chapter_Directory": Options.DefaultPresets[
                preset_id
            ].Default_Chapter_Directory,
            "Default_Chapter_Extensions": Options.DefaultPresets[
                preset_id
            ].Default_Chapter_Extensions,
            "Default_Attachment_Directory": Options.DefaultPresets[
                preset_id
            ].Default_Attachment_Directory,
            "Default_Destination_Directory": Options.DefaultPresets[
                preset_id
            ].Default_Destination_Directory,
            "Default_Favorite_Subtitle_Languages": Options.DefaultPresets[
                preset_id
            ].Default_Favorite_Subtitle_Languages,
            "Default_Favorite_Audio_Languages": Options.DefaultPresets[
                preset_id
            ].Default_Favorite_Audio_Languages,
        }
        default_presets_data.append(temp_default_preset)
    options_data = {
        "Presets": default_presets_data,
        "FavoritePresetId": Options.FavoritePresetId,
        "Dark_Mode": Options.Dark_Mode,
        "Interface_Language": Options.Interface_Language,
        "Remember_Window_Placement": Options.Remember_Window_Placement,
        "Main_Window_Geometry": Options.Main_Window_Geometry,
        "Main_Window_Maximized": Options.Main_Window_Maximized,
        "Attachment_Expert_Mode_Info_Message_Show": Options.Attachment_Expert_Mode_Info_Message_Show,
        "Attachment_Filter_Unused_Fonts": Options.Attachment_Filter_Unused_Fonts,
        "Attachment_Trim_Unused_Glyphs": Options.Attachment_Trim_Unused_Glyphs,
        "Attachment_Filter_Embedded_Fonts": Options.Attachment_Filter_Embedded_Fonts,
        "Choose_Preset_On_Startup": Options.Choose_Preset_On_Startup,
        "Update_Check_Enabled": Options.Update_Check_Enabled,
        "Update_Check_Auto": Options.Update_Check_Auto,
        "Update_Skipped_Version": Options.Update_Skipped_Version,
        "Update_Check_Tools_Enabled": Options.Update_Check_Tools_Enabled,
        "Update_Tools_Skipped_Version": Options.Update_Tools_Skipped_Version,
        "Update_Tools_Last_Check": Options.Update_Tools_Last_Check,
        "Compare_Ignore_Format": Options.Compare_Ignore_Format,
        "Compare_Ignore_Whitespace": Options.Compare_Ignore_Whitespace,
        "Compare_Ignore_Numbering": Options.Compare_Ignore_Numbering,
        "Compare_Tolerance_Ms": Options.Compare_Tolerance_Ms,
        "Compare_Show_Codes": Options.Compare_Show_Codes,
        "Compare_Pair_Identical_Slots": Options.Compare_Pair_Identical_Slots,
        "Compare_Fast_Extract": Options.Compare_Fast_Extract,
        "Compare_Cache_Max_Age_Days": Options.Compare_Cache_Max_Age_Days,
        "Font_Cache_Max_Age_Days": Options.Font_Cache_Max_Age_Days,
        "CrSubfix_History_Max_Age_Days": Options.CrSubfix_History_Max_Age_Days,
        "Subtitle_Karaoke_Tag_Filter": Options.Subtitle_Karaoke_Tag_Filter,
        "Subtitle_Karaoke_Style_Keywords": Options.Subtitle_Karaoke_Style_Keywords,
        "Subtitle_Karaoke_Effect_Keywords": Options.Subtitle_Karaoke_Effect_Keywords,
        "Subtitle_Favorite_Track_Names": Options.Subtitle_Favorite_Track_Names,
        "Audio_Favorite_Track_Names": Options.Audio_Favorite_Track_Names,
        "Video_Favorite_Track_Names": Options.Video_Favorite_Track_Names,
        "File_Title_Source": Options.File_Title_Source,
        "File_Title_Custom_Text": Options.File_Title_Custom_Text,
    }
    options_file_path = Path(SettingJsonInfoFilePath)
    with open(options_file_path, "w+", encoding="UTF-8") as option_file:
        json.dump(options_data, option_file, indent=4)


def read_option_file(option_file):
    option_file_path = Path(option_file)
    if option_file_path.is_file():
        with open(option_file_path, "r+", encoding="UTF-8") as option_file:
            data = json.load(option_file)
            presets = get_data_from_json(
                json_data=data, attribute="Presets", default_value="Old"
            )
            if presets == "Old":
                preset_number = 1
            else:
                preset_number = len(presets)
            Options.DefaultPresets.clear()
            for preset_id in range(preset_number):
                temp_default_preset = SingleDefaultPresetsData()
                temp_default_preset.Preset_Name = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Preset_Name",
                    default_value=f"Preset #{preset_id + 1}",
                )
                temp_default_preset.Default_Video_Directory = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Video_Directory",
                    default_value="",
                )
                temp_default_preset.Default_Video_Extensions = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Video_Extensions",
                    default_value=["MKV"],
                )
                temp_default_preset.Default_Subtitle_Directory = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Subtitle_Directory",
                    default_value="",
                )
                temp_default_preset.Default_Subtitle_Extensions = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Subtitle_Extensions",
                    default_value=["ASS"],
                )
                temp_default_preset.Default_Subtitle_Language = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Subtitle_Language",
                    default_value="English",
                )
                temp_default_preset.Default_Audio_Directory = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Audio_Directory",
                    default_value="",
                )
                temp_default_preset.Default_Audio_Extensions = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Audio_Extensions",
                    default_value=["AAC"],
                )
                temp_default_preset.Default_Audio_Language = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Audio_Language",
                    default_value="English",
                )
                temp_default_preset.Default_Chapter_Directory = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Chapter_Directory",
                    default_value="",
                )
                temp_default_preset.Default_Chapter_Extensions = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Chapter_Extensions",
                    default_value=["XML"],
                )
                temp_default_preset.Default_Attachment_Directory = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Attachment_Directory",
                    default_value="",
                )
                temp_default_preset.Default_Destination_Directory = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Destination_Directory",
                    default_value="",
                )
                temp_default_preset.Default_Favorite_Subtitle_Languages = (
                    get_data_from_json(
                        json_data=presets[preset_id],
                        attribute="Default_Favorite_Subtitle_Languages",
                        default_value=["English", "Arabic"],
                    )
                )
                temp_default_preset.Default_Favorite_Audio_Languages = get_data_from_json(
                    json_data=presets[preset_id],
                    attribute="Default_Favorite_Audio_Languages",
                    default_value=["English", "Arabic"],
                )
                Options.DefaultPresets.append(temp_default_preset)
            Options.FavoritePresetId = get_data_from_json(
                json_data=data, attribute="FavoritePresetId", default_value=0
            )
            Options.Dark_Mode = get_data_from_json(
                json_data=data, attribute="Dark_Mode", default_value=False
            )
            Options.Interface_Language = get_data_from_json(
                json_data=data, attribute="Interface_Language", default_value="en"
            )
            if Options.Interface_Language not in ("en", "es"):
                Options.Interface_Language = "en"
            Options.Remember_Window_Placement = get_data_from_json(
                json_data=data,
                attribute="Remember_Window_Placement",
                default_value=False,
            )
            Options.Main_Window_Geometry = get_data_from_json(
                json_data=data, attribute="Main_Window_Geometry", default_value={}
            )
            if not isinstance(Options.Main_Window_Geometry, dict):
                Options.Main_Window_Geometry = {}
            Options.Main_Window_Maximized = bool(
                get_data_from_json(
                    json_data=data,
                    attribute="Main_Window_Maximized",
                    default_value=False,
                )
            )
            Options.Attachment_Expert_Mode_Info_Message_Show = get_data_from_json(
                json_data=data,
                attribute="Attachment_Expert_Mode_Info_Message_Show",
                default_value=True,
            )
            Options.Attachment_Filter_Unused_Fonts = get_data_from_json(
                json_data=data,
                attribute="Attachment_Filter_Unused_Fonts",
                default_value=False,
            )
            Options.Attachment_Trim_Unused_Glyphs = get_data_from_json(
                json_data=data,
                attribute="Attachment_Trim_Unused_Glyphs",
                default_value=False,
            )
            Options.Attachment_Filter_Embedded_Fonts = get_data_from_json(
                json_data=data,
                attribute="Attachment_Filter_Embedded_Fonts",
                default_value=False,
            )
            Options.Choose_Preset_On_Startup = get_data_from_json(
                json_data=data, attribute="Choose_Preset_On_Startup", default_value=False
            )
            Options.Update_Check_Enabled = get_data_from_json(
                json_data=data, attribute="Update_Check_Enabled", default_value=True
            )
            Options.Update_Check_Auto = get_data_from_json(
                json_data=data, attribute="Update_Check_Auto", default_value=True
            )
            Options.Update_Skipped_Version = str(
                get_data_from_json(
                    json_data=data,
                    attribute="Update_Skipped_Version",
                    default_value="",
                )
                or ""
            )
            Options.Update_Check_Tools_Enabled = get_data_from_json(
                json_data=data, attribute="Update_Check_Tools_Enabled", default_value=True
            )
            Options.Update_Tools_Skipped_Version = str(
                get_data_from_json(
                    json_data=data,
                    attribute="Update_Tools_Skipped_Version",
                    default_value="",
                )
                or ""
            )
            Options.Update_Tools_Last_Check = str(
                get_data_from_json(
                    json_data=data,
                    attribute="Update_Tools_Last_Check",
                    default_value="",
                )
                or ""
            )
            Options.Compare_Ignore_Format = bool(
                get_data_from_json(
                    json_data=data,
                    attribute="Compare_Ignore_Format",
                    default_value=True,
                )
            )
            Options.Compare_Ignore_Whitespace = bool(
                get_data_from_json(
                    json_data=data,
                    attribute="Compare_Ignore_Whitespace",
                    default_value=False,
                )
            )
            Options.Compare_Ignore_Numbering = bool(
                get_data_from_json(
                    json_data=data,
                    attribute="Compare_Ignore_Numbering",
                    default_value=True,
                )
            )
            try:
                Options.Compare_Tolerance_Ms = max(
                    0,
                    int(
                        get_data_from_json(
                            json_data=data,
                            attribute="Compare_Tolerance_Ms",
                            default_value=500,
                        )
                    ),
                )
            except (TypeError, ValueError):
                Options.Compare_Tolerance_Ms = 500
            Options.Compare_Show_Codes = bool(
                get_data_from_json(
                    json_data=data,
                    attribute="Compare_Show_Codes",
                    default_value=False,
                )
            )
            Options.Compare_Pair_Identical_Slots = bool(
                get_data_from_json(
                    json_data=data,
                    attribute="Compare_Pair_Identical_Slots",
                    default_value=False,
                )
            )
            Options.Compare_Fast_Extract = bool(
                get_data_from_json(
                    json_data=data,
                    attribute="Compare_Fast_Extract",
                    default_value=True,
                )
            )
            try:
                Options.Compare_Cache_Max_Age_Days = max(
                    1,
                    int(
                        get_data_from_json(
                            json_data=data,
                            attribute="Compare_Cache_Max_Age_Days",
                            default_value=7,
                        )
                    ),
                )
            except (TypeError, ValueError):
                Options.Compare_Cache_Max_Age_Days = 7
            try:
                Options.Font_Cache_Max_Age_Days = max(
                    1,
                    int(
                        get_data_from_json(
                            json_data=data,
                            attribute="Font_Cache_Max_Age_Days",
                            default_value=2,
                        )
                    ),
                )
            except (TypeError, ValueError):
                Options.Font_Cache_Max_Age_Days = 2
            try:
                Options.CrSubfix_History_Max_Age_Days = max(
                    1,
                    min(
                        365,
                        int(
                            get_data_from_json(
                                json_data=data,
                                attribute="CrSubfix_History_Max_Age_Days",
                                default_value=30,
                            )
                        ),
                    ),
                )
            except (TypeError, ValueError):
                Options.CrSubfix_History_Max_Age_Days = 30
            Options.Subtitle_Karaoke_Tag_Filter = get_data_from_json(
                json_data=data,
                attribute="Subtitle_Karaoke_Tag_Filter",
                default_value=True,
            )
            Options.Subtitle_Karaoke_Style_Keywords = normalize_keywords_list(
                get_data_from_json(
                    json_data=data,
                    attribute="Subtitle_Karaoke_Style_Keywords",
                    default_value=DEFAULT_SUBTITLE_KARAOKE_STYLE_KEYWORDS,
                )
            )
            Options.Subtitle_Karaoke_Effect_Keywords = normalize_keywords_list(
                get_data_from_json(
                    json_data=data,
                    attribute="Subtitle_Karaoke_Effect_Keywords",
                    default_value=DEFAULT_SUBTITLE_KARAOKE_EFFECT_KEYWORDS,
                )
            )
            Options.Subtitle_Favorite_Track_Names = normalize_track_names_list(
                get_data_from_json(
                    json_data=data,
                    attribute="Subtitle_Favorite_Track_Names",
                    default_value=[],
                )
            )
            Options.Audio_Favorite_Track_Names = normalize_track_names_list(
                get_data_from_json(
                    json_data=data,
                    attribute="Audio_Favorite_Track_Names",
                    default_value=[],
                )
            )
            Options.Video_Favorite_Track_Names = normalize_track_names_list(
                get_data_from_json(
                    json_data=data,
                    attribute="Video_Favorite_Track_Names",
                    default_value=[],
                )
            )
            Options.File_Title_Source = normalize_file_title_source(
                get_data_from_json(
                    json_data=data,
                    attribute="File_Title_Source",
                    default_value=FILE_TITLE_KEEP,
                )
            )
            Options.File_Title_Custom_Text = normalize_file_title_custom_text(
                get_data_from_json(
                    json_data=data,
                    attribute="File_Title_Custom_Text",
                    default_value="",
                )
            )
    save_options()
