from PySide6.QtWidgets import QCheckBox

from packages.Startup.I18n import tr
from packages.Startup.Options import save_options
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Widgets.HintCheckBox import HintCheckBox


class TrimUnusedGlyphsCheckBox(HintCheckBox):
    def __init__(self):
        super().__init__()
        self.hint_when_enabled = tr(
            "Keeps every Latin letter plus the characters the subtitles actually "
            "use.<br>"
            "Drops the non-Latin glyphs the subtitles do not use."
        )
        self.hint_extra = tr(
            "<br>Requires '<b>Attach Only Fonts Used by Subtitles</b>' to be enabled"
        )
        self.setText(tr("Trim non-Latin Letters"))
        self.trim_available = False
        # Starts gated until the attachment tab reports the queue/filter state.
        self.queue_enabled = False
        self.toggled.connect(self.change_global_trim_unused_glyphs)
        self.refresh_enabled_state()

    # noinspection PyMethodMayBeStatic
    def change_global_trim_unused_glyphs(self, new_state):
        GlobalSetting.ATTACHMENT_TRIM_UNUSED_GLYPHS = new_state
        save_options()

    def set_trim_available(self, available: bool):
        self.trim_available = available
        self.refresh_enabled_state()

    def refresh_enabled_state(self):
        QCheckBox.setEnabled(self, self.queue_enabled and self.trim_available)
        if not self.trim_available:
            tip = self.hint_when_enabled + self.hint_extra
        elif not self.queue_enabled and not GlobalSetting.JOB_QUEUE_EMPTY:
            tip = self.hint_when_enabled + "<br>" + GlobalSetting.DISABLE_TOOLTIP
        else:
            tip = self.hint_when_enabled
        QCheckBox.setToolTip(self, tip)
