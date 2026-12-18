import platform
import sys
import typing

from PySide6.QtCore import QRect, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMainWindow

from packages.Startup.Options import Options, save_options

if sys.platform == "win32":
    from ctypes import byref, c_bool, sizeof, windll
    from ctypes.wintypes import BOOL
else:
    if typing.TYPE_CHECKING:
        from ctypes import byref, c_bool, sizeof, windll
        from ctypes.wintypes import BOOL


class MyMainWindow(QMainWindow):
    def __init__(self, args, parent=None):
        super().__init__()
        self.is_dark_mode_supported = False
        self.is_os_windows = sys.platform == "win32"
        if self.is_os_windows:
            dwm_api = windll.LoadLibrary("dwmapi")
            try:
                windows_version = int(platform.version().split(".")[2])
            except Exception:
                windows_version = 1
            if windows_version < 19041:
                self.dwnwa_use_immersive_dark_mode = 19
            else:
                self.dwnwa_use_immersive_dark_mode = 20
            self.dwmSetWindowAttribute = dwm_api.DwmSetWindowAttribute

    def apply_saved_window_placement(self, default_width: int, default_height: int):
        self._center_on_show = True
        self.resize(default_width, default_height)
        if not Options.Remember_Window_Placement:
            return
        geometry = self.get_saved_window_geometry()
        if not geometry:
            return
        if self.restore_saved_window_geometry(geometry):
            self._center_on_show = False

    def restore_saved_window_geometry(self, geometry) -> bool:
        """Restore saved geometry, clamped to the screen where it was visible."""
        screen = self._screen_for_geometry(geometry)
        if screen is None:
            return False
        area = screen.availableGeometry()
        width = min(geometry["width"], area.width())
        height = min(geometry["height"], area.height())
        x = geometry["x"]
        y = geometry["y"]
        x = max(area.x(), min(x, area.x() + area.width() - width))
        y = max(area.y(), min(y, area.y() + area.height() - height))
        self.setGeometry(x, y, width, height)
        return True

    @staticmethod
    def _screen_for_geometry(geometry):
        window_rect = QRect(
            geometry["x"], geometry["y"], geometry["width"], geometry["height"]
        )
        best_screen = None
        best_area = 0
        for screen in QApplication.screens():
            intersection = screen.availableGeometry().intersected(window_rect)
            if not intersection.isValid():
                continue
            area = intersection.width() * intersection.height()
            if area > best_area:
                best_area = area
                best_screen = screen
        return best_screen

    def center_on_available_screen(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        frame = self.frameGeometry()
        extra_width = max(0, frame.width() - self.width())
        extra_height = max(0, frame.height() - self.height())
        target_width = min(self.width(), max(0, area.width() - extra_width))
        target_height = min(self.height(), max(0, area.height() - extra_height))
        if target_width != self.width() or target_height != self.height():
            self.resize(target_width, target_height)
            frame = self.frameGeometry()
        frame.moveCenter(area.center())
        self.move(frame.topLeft())

    def _center_after_show(self):
        if getattr(self, "_center_on_show", False) and not self.isMaximized():
            self.center_on_available_screen()

    def clamp_frame_to_available_screen(self):
        if self.isMaximized():
            return
        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        frame = self.frameGeometry()
        if frame.width() <= area.width():
            target_x = max(
                area.x(), min(frame.x(), area.x() + area.width() - frame.width())
            )
        else:
            target_x = area.x()
        if frame.height() <= area.height():
            target_y = max(
                area.y(), min(frame.y(), area.y() + area.height() - frame.height())
            )
        else:
            target_y = area.y()
        if target_x != frame.x() or target_y != frame.y():
            self.move(target_x, target_y)

    def get_saved_window_geometry(self):
        geometry = Options.Main_Window_Geometry
        if not isinstance(geometry, dict):
            return None
        try:
            width = int(geometry["width"])
            height = int(geometry["height"])
            x = int(geometry["x"])
            y = int(geometry["y"])
        except (KeyError, TypeError, ValueError):
            return None
        if width < 640 or height < 360:
            return None
        return {"x": x, "y": y, "width": width, "height": height}

    def show_saved_window(self):
        if Options.Remember_Window_Placement and Options.Main_Window_Maximized:
            self.showMaximized()
        else:
            self.showNormal()
            if getattr(self, "_center_on_show", False):
                self.center_on_available_screen()
                QTimer.singleShot(0, self._center_after_show)
            else:
                self.clamp_frame_to_available_screen()
                QTimer.singleShot(0, self.clamp_frame_to_available_screen)
        self.raise_()
        self.activateWindow()

    def save_window_placement(self):
        if not Options.Remember_Window_Placement:
            return
        geometry = self.normalGeometry()
        if not geometry.isValid():
            geometry = self.geometry()
        Options.Main_Window_Geometry = {
            "x": geometry.x(),
            "y": geometry.y(),
            "width": geometry.width(),
            "height": geometry.height(),
        }
        Options.Main_Window_Maximized = self.isMaximized()
        save_options()

    def closeEvent(self, event: QCloseEvent):
        self.save_window_placement()
        super().closeEvent(event)

    def set_dark_mode(self, on):
        if self.is_os_windows:
            self.dwmSetWindowAttribute(
                int(self.winId()),
                self.dwnwa_use_immersive_dark_mode,
                byref(c_bool(on)),
                sizeof(BOOL),
            )
            # to force redraw of title bar
            self.resize(self.width(), self.height() + 1)
            self.resize(self.width(), self.height() - 1)
