from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox

from packages.Startup.I18n import tr
from packages.Startup.Options import save_options
from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Widgets.HintCheckBox import HintCheckBox


class FilterEmbeddedFontsCheckBox(HintCheckBox):
    is_checked_signal = Signal(bool)

    def __init__(self):
        super().__init__()
        self.hint_when_enabled = tr(
            "Extract the fonts embedded in each MKV and filter them against the "
            "subtitles like your folder fonts.<br>"
            "Both your external subtitles and the MKV's own embedded subtitles are "
            "used to decide which families to keep.<br>"
            "The MKV's original attachments are discarded and only the kept fonts "
            "are re-attached<br>"
            "(this automatically enables 'Discard Old Attachments')."
        )
        self.hint_extra = tr(
            "<br>Requires '<b>Attach Only Fonts Used by Subtitles</b>' to be enabled"
        )
        self.setText(tr("Filter Embedded Fonts"))
        self.embedded_available = False
        # Starts gated until the attachment tab reports the queue/filter state.
        self.queue_enabled = False
        self.toggled.connect(self.change_global_filter_embedded_fonts)
        self.refresh_enabled_state()

    # noinspection PyMethodMayBeStatic
    def change_global_filter_embedded_fonts(self, new_state):
        GlobalSetting.ATTACHMENT_FILTER_EMBEDDED_FONTS = new_state
        self.is_checked_signal.emit(new_state)
        save_options()

    def set_embedded_available(self, available: bool):
        self.embedded_available = available
        self.refresh_enabled_state()

    def refresh_enabled_state(self):
        QCheckBox.setEnabled(self, self.queue_enabled and self.embedded_available)
        if not self.embedded_available:
            tip = self.hint_when_enabled + self.hint_extra
        elif not self.queue_enabled and not GlobalSetting.JOB_QUEUE_EMPTY:
            tip = self.hint_when_enabled + "<br>" + GlobalSetting.DISABLE_TOOLTIP
        else:
            tip = self.hint_when_enabled
        QCheckBox.setToolTip(self, tip)
