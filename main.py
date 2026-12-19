# -*- coding: utf-8 -*-
# ruff: noqa: I001  # import order matters: MainApplication creates QApplication first
# import faulthandler
import logging
import signal
import sys
from traceback import format_exception

import psutil
from packages.Startup.MainApplication import MainApplication
from packages.Startup import GlobalFiles
from packages.Startup import GlobalIcons
from packages.Startup.I18n import tr
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication
from packages.Widgets.WarningDialog import WarningDialog

if sys.platform == "win32":
    import ctypes

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("myappid")
    from packages.MainWindow import MainWindow
else:
    from packages.MainWindowNonWindowsSystem import (
        MainWindowNonWindowsSystem as MainWindow,
    )

# faulthandler.enable()
window: MainWindow
app: QApplication


def setup_application_font():
    try:
        font_id = QFontDatabase.addApplicationFont(str(GlobalFiles.MyFontPath))
        font_name = QFontDatabase.applicationFontFamilies(font_id)[0]
        font = QFont(font_name, 10)
        app.setFont(font)
    except Exception:
        warning_dialog = WarningDialog(
            window_title=tr("Missing Fonts"),
            info_message=tr(
                "Can't find 'OpenSans' font at "
                "../Resources/Fonts/OpenSans.ttf\n"
                "application will use default font"
            ),
        )
        warning_dialog.execute()


def create_application():
    global app
    app = MainApplication
    app.setWindowIcon(GlobalIcons.AppIcon)


def create_window():
    global window
    window = MainWindow(sys.argv)


def run_application():
    app_execute = app.exec()
    kill_all_children()
    sys.exit(app_execute)


def kill_all_children():
    current_process = psutil.Process()
    children = current_process.children(recursive=True)
    for child in children:
        try:
            child.send_signal(signal.SIGTERM)
        except (psutil.AccessDenied, psutil.NoSuchProcess, ProcessLookupError):
            logging.debug("Could not terminate child process %s", child.pid)


def logger_exception(exception_type, exception_value, exception_trace_back):
    for string in format_exception(exception_type, exception_value, exception_trace_back):
        logging.error(string)


def setup_logger():
    # GlobalFiles already called basicConfig at import time (tool detection
    # logs); force=True replaces those handlers so app_log.txt gets ours.
    # Re-emit the resolved tool paths/versions so startup diagnostics are
    # not lost with the replaced handlers.
    logging.basicConfig(
        format="(%(asctime)s): %(name)s [%(levelname)s]: %(message)s",
        datefmt="%m/%d/%Y %I:%M:%S %p",
        level=logging.DEBUG,
        handlers=[
            logging.FileHandler(
                filename=GlobalFiles.AppLogFilePath, encoding="utf-8", mode="a+"
            ),
            logging.StreamHandler(),
        ],
        force=True,
    )
    logging.info(
        "mkvmerge: %s (%s)", GlobalFiles.MKVMERGE_PATH, GlobalFiles.MKVMERGE_VERSION
    )
    logging.info(
        "mkvpropedit: %s (%s)",
        GlobalFiles.MKVPROPEDIT_PATH,
        GlobalFiles.MKVPROPEDIT_VERSION,
    )
    logging.info(
        "mkvextract: %s (%s)",
        GlobalFiles.MKVEXTRACT_PATH,
        GlobalFiles.MKVEXTRACT_VERSION,
    )
    sys.excepthook = logger_exception


def cleanup_font_caches_at_startup() -> None:
    try:
        from packages.Tabs.AttachmentTab.FontAnalysis import (
            cleanup_old_font_caches,
        )

        cleanup_old_font_caches()
    except Exception as error:
        logging.warning("Font cache startup cleanup failed: %s", error)


def cleanup_compare_cache_at_startup() -> None:
    try:
        from packages.Tabs.SubtitleTab.Widgets.Compare.session_builder import (
            cleanup_compare_cache,
        )

        try:
            from packages.Startup.Options import Options

            max_age = int(Options.Compare_Cache_Max_Age_Days)
        except Exception:
            max_age = 7
        n, _mb = cleanup_compare_cache(max_age)
        if n:
            logging.info("Compare cache startup cleanup: %d files", n)
    except Exception as error:
        logging.warning("Compare cache startup cleanup failed: %s", error)


def cleanup_crsubfix_history_at_startup() -> None:
    try:
        from packages.Tabs.SubtitleTab.Widgets.CrSubfix.history import (
            DEFAULT_HISTORY_MAX_AGE_DAYS,
            cleanup_history,
        )

        try:
            from packages.Startup.Options import Options

            max_age = int(Options.CrSubfix_History_Max_Age_Days)
        except Exception:
            max_age = DEFAULT_HISTORY_MAX_AGE_DAYS
        stats = cleanup_history(max_age)
        if stats.get("variants_removed") or stats.get("files_removed"):
            logging.info(
                "Cr-subfix history startup cleanup: %d variants, %d files",
                int(stats.get("variants_removed") or 0),
                int(stats.get("files_removed") or 0),
            )
    except Exception as error:
        logging.warning("Cr-subfix history startup cleanup failed: %s", error)


if __name__ == "__main__":
    setup_logger()
    cleanup_font_caches_at_startup()
    cleanup_compare_cache_at_startup()
    cleanup_crsubfix_history_at_startup()
    create_application()
    setup_application_font()
    create_window()
    run_application()
