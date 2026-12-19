import sys
from pathlib import Path

import cx_Freeze

from packages.Startup.Version import RELEASE_SUFFIX, VERSION

FINAL_VERSION = f"{VERSION}{RELEASE_SUFFIX}"

icon_suffix = ".png"
program_suffix = ""
if sys.platform == "win32":
    system = "Windows64"
    program_suffix = ".exe"
    icon_suffix = ".ico"
elif sys.platform == "linux":
    system = "Linux"
else:
    system = "Other Systems"

include_files = [
    [
        "Resources/Languages/iso639_language_list.json",
        "Resources/Languages/iso639_language_list.json",
    ],
    ["Resources/Languages/ui/", "Resources/Languages/ui/"],
    ["Resources/Icons/", "Resources/Icons/"],
    ["Resources/Fonts/OpenSans.ttf", "Resources/Fonts/OpenSans.ttf"],
    [
        "packages/Tabs/SubtitleTab/Widgets/Compare/web/",
        "packages/Tabs/SubtitleTab/Widgets/Compare/web/",
    ],
    [
        "packages/Tabs/SubtitleTab/Widgets/Compare/engine/",
        "packages/Tabs/SubtitleTab/Widgets/Compare/engine/",
    ],
    [
        "packages/Tabs/SubtitleTab/Widgets/Compare/comparator_app.py",
        "packages/Tabs/SubtitleTab/Widgets/Compare/comparator_app.py",
    ],
    [
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/web/",
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/web/",
    ],
    [
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/engine/",
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/engine/",
    ],
    [
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/core/",
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/core/",
    ],
    [
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/crsubfix_app.py",
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/crsubfix_app.py",
    ],
    [
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/history.py",
        "packages/Tabs/SubtitleTab/Widgets/CrSubfix/history.py",
    ],
]

for tool in ["mkvmerge", "mkvpropedit", "mkvextract"]:
    src = f"Resources/Tools/{system}/{tool}{program_suffix}"
    dst = f"Resources/Tools/{system}/{tool}{program_suffix}"
    lib = f"Resources/Tools/{system}/lib"
    lib_dst = f"Resources/Tools/{system}/lib"
    if Path(src).resolve().exists():
        include_files.append([src, dst])
    if Path(lib).resolve().exists():
        include_files.append([lib, lib_dst])

try:
    import certifi

    certifi_pem = Path(certifi.where())
    if certifi_pem.is_file():
        # certifi resolves the bundle next to its own package, which lands
        # in lib/ when frozen; keep that layout so certifi.where() works.
        include_files.append([str(certifi_pem), "lib/certifi/cacert.pem"])
    else:
        print("WARNING: certifi bundle not found, frozen app uses system TLS store")
except ImportError:
    print("WARNING: certifi not installed, frozen app uses system TLS store")

build_exe_options = {
    "include_files": include_files,
    "zip_include_packages": ["PySide6", "comtypes"],
    "optimize": 2,
}

cx_Freeze.setup(
    name="mkv-muxing-batch-gui",
    version=FINAL_VERSION,
    description="Batch gui program to mux mkv files",
    options={
        "build_exe": build_exe_options,
    },
    executables=[
        {
            "script": "main.py",
            "base": "gui",
            "icon": f"Resources/Icons/App{icon_suffix}",
            "copyright": "Copyright (c) AlwaysBorderRadius",
            "target_name": "mkv-muxing-batch-gui",
        },
        {
            "script": "packages/Tabs/SubtitleTab/Widgets/Compare/comparator_app.py",
            "base": "gui" if sys.platform == "win32" else None,
            "icon": f"Resources/Icons/App{icon_suffix}",
            "copyright": "Copyright (c) AlwaysBorderRadius",
            "target_name": "compare-subs",
        },
        {
            "script": "packages/Tabs/SubtitleTab/Widgets/CrSubfix/crsubfix_app.py",
            "base": "gui" if sys.platform == "win32" else None,
            "icon": f"Resources/Icons/App{icon_suffix}",
            "copyright": "Copyright (c) AlwaysBorderRadius",
            "target_name": "cr-subfix-subs",
        },
    ],
)
