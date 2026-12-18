from PySide6.QtCore import Signal

from packages.Startup.I18n import tr
from packages.Startup.Options import save_options
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Widgets.HintCheckBox import HintCheckBox


class FilterUnusedFontsCheckBox(HintCheckBox):
    is_checked_signal = Signal(bool)

    def __init__(self):
        super().__init__()
        self.hint_when_enabled = tr(
            "Only attach the fonts that each video's subtitles actually use.<br>"
            "Every video keeps just the fonts whose family is referenced by its own "
            "subtitles.<br>"
            "The attachment list is shared by all videos."
        )
        self.setText(tr("Attach Only Fonts Used by Subtitles"))
        self.toggled.connect(self.change_global_filter_unused_fonts)
        self.setToolTip(self.hint_when_enabled)

    # noinspection PyMethodMayBeStatic
    def change_global_filter_unused_fonts(self, new_state):
        GlobalSetting.ATTACHMENT_FILTER_UNUSED_FONTS = new_state
        self.is_checked_signal.emit(new_state)
        save_options()
