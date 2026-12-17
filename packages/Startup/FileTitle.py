import json
import os

FILE_TITLE_KEEP = "keep"
FILE_TITLE_CUSTOM = "custom"
FILE_TITLE_FILENAME = "filename"
FILE_TITLE_REMOVE = "remove"
FILE_TITLE_SOURCES = (
    FILE_TITLE_KEEP,
    FILE_TITLE_CUSTOM,
    FILE_TITLE_FILENAME,
    FILE_TITLE_REMOVE,
)

FILE_TITLE_ACTION_KEEP = "keep"
FILE_TITLE_ACTION_SET = "set"
FILE_TITLE_ACTION_REMOVE = "remove"


def normalize_file_title_source(source: str) -> str:
    value = str(source or "").strip().lower()
    if value in FILE_TITLE_SOURCES:
        return value
    return FILE_TITLE_KEEP


def normalize_file_title_custom_text(text: str | None) -> str:
    if text is None:
        return ""
    return str(text)


def get_file_title_stem(video_name: str) -> str:
    return os.path.splitext(str(video_name))[0]


def is_file_title_setting_active(source: str, custom_text: str) -> bool:
    source = normalize_file_title_source(source)
    if source == FILE_TITLE_CUSTOM:
        return bool(normalize_file_title_custom_text(custom_text).strip())
    return source in (FILE_TITLE_FILENAME, FILE_TITLE_REMOVE)


def resolve_file_title(
    source: str, custom_text: str, video_name: str
) -> tuple[str, str]:
    """Return (action, title) for one file.

    The action is 'keep' (no change), 'set' (write title) or 'remove'
    (delete the Title tag). An empty custom text is a safe no-op so the
    explicit Remove action is never triggered by accident. Filename uses
    the source file stem (later output renames such as CRC do not change it).
    """
    source = normalize_file_title_source(source)
    if source == FILE_TITLE_CUSTOM:
        title = normalize_file_title_custom_text(custom_text)
        if not title.strip():
            return FILE_TITLE_ACTION_KEEP, ""
        return FILE_TITLE_ACTION_SET, title
    if source == FILE_TITLE_FILENAME:
        title = get_file_title_stem(video_name)
        if not title:
            return FILE_TITLE_ACTION_KEEP, ""
        return FILE_TITLE_ACTION_SET, title
    if source == FILE_TITLE_REMOVE:
        return FILE_TITLE_ACTION_REMOVE, ""
    return FILE_TITLE_ACTION_KEEP, ""


def json_option_line(value: str) -> str:
    # json.dumps escapes quotes/backslashes/newlines so arbitrary user text
    # cannot break the mkvmerge/mkvpropedit JSON option file.
    return "\n  " + json.dumps(str(value), ensure_ascii=False) + ","


def build_mkvmerge_file_title_command(
    source: str, custom_text: str, video_name: str
) -> str:
    action, title = resolve_file_title(source, custom_text, video_name)
    if action == FILE_TITLE_ACTION_KEEP:
        return ""
    if action == FILE_TITLE_ACTION_SET:
        return json_option_line("--title") + json_option_line(title)
    return json_option_line("--title") + json_option_line("")


def build_mkvpropedit_file_title_command(
    source: str, custom_text: str, video_name: str
) -> str:
    action, title = resolve_file_title(source, custom_text, video_name)
    if action == FILE_TITLE_ACTION_KEEP:
        return ""
    if action == FILE_TITLE_ACTION_SET:
        return (
            json_option_line("--edit")
            + json_option_line("info")
            + json_option_line("--set")
            + json_option_line("title=" + title)
        )
    return (
        json_option_line("--edit")
        + json_option_line("info")
        + json_option_line("--delete")
        + json_option_line("title")
    )
