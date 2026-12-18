# MKV Muxing Batch GUI

🇬🇧 English | [🇪🇸 Español](README.es.md)

A robust application for muxing(merging) videos with subtitles, audios, chapters, attachments alongside many customization options.

## What's different in this fork?

- Sync subtitle start times: fix subtitle batches that don't start at the correct time by auto-calculating the delay based on a correctly timed subtitle batch.
- Save frequently used subtitle track names in an editable dropdown.
- Added Latin American Spanish as a subtitle language.
- Fixed `Modify Old Tracks`: no longer normalizes regional codes like `es-419` or `es-ES` to Spanish, nor rewrites the language when touching other properties (default/forced/name); it distinguishes Spanish (LA) from Spanish (Spain) and only applies the field you change.
- The lower table of `Modify Old Tracks` (`Information About`) shows each track's format (`Format`: AC-3, TrueHD, ASS, PGS, AVC, HEVC…) and audio channels (`Channels`: 5.1, 7.1…).
- Favorite track names for audio and video (like subtitles): managed in Options → Track Names, available as dropdowns in the Audio tab and in the Track Name column of `Modify Old Tracks`.
- Options dialog reorganized into Presets / General / Track Names tabs.
- Integrated subtitle comparator: choose the internal track per tab, compare batches in a web viewer, apply replacements into the mux queue, and keep persistent marks; includes a free A/B comparison mode with loaded sources.
- `File Title` in Mux Setting: keep, customize, use the file name, or remove the title in both mkvmerge and mkvpropedit.
- Bilingual English / Spanish interface selectable in Settings → General (defaults to English; change applies on restart).
- `Modify Old Tracks` improvements: arrows to reorder tracks, favorite-name editing and reordering, Track Name / Track Language columns, and stable column widths.
- Portable tools updated to MKVToolNix v104.0 ('Chimera'): mkvmerge, mkvextract and mkvpropedit.
- Update notifier (notify-only, never downloads): app against the fork's `releases/latest` plus MKVToolNix against its official `latest-release.xml`. `Check for updates` button in About and settings in Settings (enabled, auto/manual, skipped version).
- Removed unused and obsolete files and dependencies, and reorganized portable installation folder.
- Windows only, portable only.

> [!WARNING]
> Issue reports and feature feedback are welcome, but my priority is to add or improve features that I use or need.
> Also, heavily vibe-coded, but heavily tested.

[![Github All Releases](https://img.shields.io/github/downloads/AlwaysBorderRadius/mkv-muxing-batch-gui/total.svg?color=4DC71F&label=Downloads&logo=github)](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/releases/latest)

- [MKV Muxing Batch GUI](#mkv-muxing-batch-gui)
  - [✨App Preview](#app-preview)
  - [📖Features](#features)
    - [Video Options](#video-options)
    - [Subtitle Options](#subtitle-options)
    - [Audio Options](#audio-options)
    - [Chapter Options](#chapter-options)
    - [Attachment Options](#attachment-options)
    - [Source Files Options](#source-files-options)
    - [Muxing Options](#muxing-options)
  - [🔔Updates](#updates)
  - [📝Notes](#notes)
  - [📁Supported Extensions](#supported-extensions)
  - [⬇Downloads](#downloads)
    - [For Linux Users](#for-linux-users)
    - [Using Python Code Version](#using-python-code-version)
    - [Updating The MKVmerge version](#updating-the-mkvmerge-version)
  - [🗺Roadmap](#roadmap)
  - [🙏Attribution](#attribution)
  - [🦟Report a Bug](#report-a-bug)
  - [🏷License](#license)

## ✨App Preview

_A preview of the application in action:_

<https://github.com/yaser01/mkv-muxing-batch-gui/assets/52576632/33f8bf3e-600c-4e0d-8ee2-ca51abdf79dc>

## 📖Features

### Video Options

- View media info of each file to monitor the video tracks
- Reorder videos by dragging their rows in the table (also with `Ctrl + Up Arrow / Ctrl + Down Arrow`)
- Change default video duration/FPS [use this feature cautiously]

### Subtitle Options

- Add new subtitles to each video file
- Subtitles names **don't have to match** videos names
- Reorder the subtitles to match the right video
- Remove files from the subtitle tab
- Set subtitles to be default/forced
- Set subtitle delay, track name, language
- Mux the new subtitle at any desired position in the output video
- Add multiple subtitles to each video file with individual settings for each subtitle

### Audio Options

- Add new audios to each video file
- Audios names **don't have to match** videos names
- Reorder the audios to match the right video
- Remove files from the audio tab
- Set audios to be default/forced
- Set audio delay, track name, language
- Mux the new audio at any desired position in the output video
- Add multiple audios to each video file with individual settings for each audio

### Chapter Options

- Add new chapters to each video file
- Chapters names **don't have to match** videos names
- Reorder the chapters to match the right video
- Remove files from the chapter tab

### Attachment Options

- Add new attachments to all video files
- Discard old attachments files from all videos
- Ability to attach file/folder for each video separately [expert mode]
- Option to prevent adding duplicate existing attachments [any existing attachment in source video will be skipped]

### Source Files Options

- Discard old subtitles
- Keep subtitles with specific language(s) and/or track id(s) while discarding any other subtitle
- Discard old audios
- Keep audios with specific language(s) or track id(s) while discarding any other audio
- Set an old subtitle track to be default/forced
- Set an old audio track to be default/forced
- Modify existing tracks **(each track separately)** like: track name,delete,set default,set forced and language, even you can change their order with the up/down arrow buttons in the table

### Muxing Options

- Override global settings by changing subtitle/audio settings (delay, track name, language) for each subtitle/audio file
- Save a log file
- Set your default directories, languages, and file extensions to be remembered for future runs
- Optimize your muxing by modifying the source file when feasible. A prompt will appear when this option is available

## 🔔Updates

- The app checks at startup (delayed, non-blocking) for a new fork release, plus MKVToolNix against its official `latest-release.xml` (the tool in use, system or portable). Notify-only, it never downloads anything.
- When something is new, a combined dialog (app + tools) shows up with `View` and independent skip per component.
- Manual check in About (`Check for updates`) and settings in Settings (notifier enabled, auto/manual, skipped version with Clear). Offline or on failure, it warns and keeps working.

## 📝Notes

> [!NOTE]
>
>1. Leaving destination folder empty will lead to overwrite source videos a popup will shown to confirm this action.
>2. When the option [make this subtitle/audio default] is activated with language/track that does not exist in the source, then the option will be ignored.
>3. When the option [keep this subtitle/audio only] is activated with language/track that does not exist in the source video, then the option will lead to output video with only chosen language/track (even if it means to discard all subtitle/audio from the source).
>4. When using `Modify Old Tracks` in video tab, the following options: (make this subtitle/audio default, keep this subtitle/audio only, mux new subtitle/audio in desired position) will be **disabled/limited**.
>5. When using `mux subtitle/audio` at same position for the same track type, they will be added respecting to the order of all other new subtitles/audio.
>6. In every tab/dialog you can reorder tracks using shortcuts `Ctrl + Up Arrow / Ctrl + Down Arrow` except for: (Attachment/Muxing Tab) and `Modify Old Tracks` (use the arrow buttons).

## 📁Supported Extensions

|     Type    |                                        Extensions                                       |
|:-----------:|:---------------------------------------------------------------------------------------:|
|   Video     | AVI, MKV, MP4, M4V, MOV, MPEG, TS, OGG, OGM, H264, H265, WEBM, WMV, IVF, M2TS, VOB      |
|  Subtitle   | ASS, SRT, SSA, SUP, PGS, MKS, VTT, SUB                                                  |
|   Audio     | AAC, AC3, FLAC, EAC3, MKA, M4A, MP3, DTS, DTSMA, THD, WAV, OGG, OPUS                    |
|   Chapter   | XML                                                                                     |

## ⬇Downloads

The app is a portable Windows 10/11 64-bit build (this fork). You can download it from the project's [releases page](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/releases/).

### For Linux Users

The deployed app available in downloads only support glibc 2.17 and above.
Before starting the app, install the following libraries [not always needed as most of them included in the app]:

```bash
sudo apt-get install -y libpugixml-dev
sudo apt-get install -y libmatroska-dev
sudo apt install libxcb-cursor0
```

### Using Python Code Version

1. Clone the repository: `git clone https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui.git`.
2. Requires `python >= 3.10` and `PySide6 >= 6.9.2` (see `pyproject.toml`), x64 systems only.
3. Create and activate a `.venv` with your Python, then run `pip install -r requirements.txt`.
4. Start without compiling with a double-click on `Run-GUI.bat` (uses `.venv\Scripts\python.exe` when present) or with `.venv\Scripts\python main.py`.
5. You may use `python3/pip3` instead of `python/pip` depending on your system.
6. For linux users if you want to use another python version from the one that is already on your system it's recommended to use `uv`, if you didn't hear about it, you may read [this](https://github.com/astral-sh/uv).
7. Also, for linux users: as this app depends on mkvtoolnix it's very recommended to install it on your system before run the app from your distro repository.

### Updating The MKVmerge version

Program will automatically detect install mkvtoolnix in this order PATH >> Common install location (Windows Only) (C:\\Program Files\\MKVToolNix) >> Portable (Resources\\Tools\\[your operating system])

You can manually update the mkvmerge version for portable version, but do this only if you're sure of what you're doing, as it may require a reinstallation:

```bash
# Navigate to the app's installation directory, e.g. on Windows:
"C:\\Program Files (x86)\\MKV Muxing Batch GUI"
# Go to Resources\\Tools\\ [your operating system], and replace mkvmerge.exe and mkvpropedit.exe with the newer version you have
```

> For linux users it's recommended to install mkvtoolnix from your distro repository and the app will automatically detect it. The tools notifier tells you the running version and the latest one.

## 🗺Roadmap

Future ideas (no guarantees): [ROADMAP.md](ROADMAP.md).
Have an idea to keep improving it? Tell me in an issue.

## 🙏Attribution

- The application relies heavily on [MKVToolNix](https://codeberg.org/mbunkus/mkvtoolnix), so a big thanks to them.
- Thanks to my friends who helped test the app and offered numerous ideas.

## 🦟Report a Bug

Any software bugs can be reported on the project's [issues page](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/issues). Suggestions for future updates are also welcome.

## 🏷License

[![GitHub](https://img.shields.io/github/license/AlwaysBorderRadius/mkv-muxing-batch-gui?style=for-the-badge)](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/blob/main/LICENSE)
