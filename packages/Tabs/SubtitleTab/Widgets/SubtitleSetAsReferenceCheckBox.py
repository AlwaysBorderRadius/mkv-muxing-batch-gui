from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox

from packages.Startup.I18n import tr
from packages.Tabs.GlobalSetting import GlobalSetting


class SubtitleSetAsReferenceCheckBox(QCheckBox):
    reference_changed_signal = Signal(int)

    def __init__(self, tab_index):
        super().__init__()
        self.tab_index = tab_index
        self.hint_when_enabled = ""
        self.setText(tr("Use as Start-Time Reference"))
        self.setToolTip(
            tr(
                "<nobr>Mark this subtitle group as the start-time reference.<br>The "
                'groups checked with "Sync Start Time To Reference" will start at the '
                "same time as this group's file (for the SAME row / video).<br>Only one "
                "group can be the reference.<br>Requires at least 2 subtitle groups.<br>"
                'Use "Review Start Lines" to see/change the detected first dialogue line.'
            )
        )
        self.stateChanged.connect(self.change_global_subtitle_set_as_reference)

    def change_global_subtitle_set_as_reference(self):
        checked = self.checkState() == Qt.CheckState.Checked
        GlobalSetting.SUBTITLE_SET_AS_REFERENCE[self.tab_index] = checked
        if checked:
            for i in GlobalSetting.SUBTITLE_SET_AS_REFERENCE:
                if i != self.tab_index:
                    GlobalSetting.SUBTITLE_SET_AS_REFERENCE[i] = False
            self.reference_changed_signal.emit(self.tab_index)

    def sync_reference_from_global(self, reference_tab_index):
        self.blockSignals(True)
        try:
            self.setChecked(self.tab_index == reference_tab_index)
        finally:
            self.blockSignals(False)
        GlobalSetting.SUBTITLE_SET_AS_REFERENCE[self.tab_index] = (
            self.tab_index == reference_tab_index
        )

    def update_check_state(self):
        self.setChecked(bool(GlobalSetting.SUBTITLE_SET_AS_REFERENCE[self.tab_index]))

    def setEnabled(self, new_state: bool):
        super().setEnabled(new_state)
        if not new_state and not GlobalSetting.JOB_QUEUE_EMPTY:
            if self.hint_when_enabled != "":
                self.setToolTip(
                    "<nobr>"
                    + self.hint_when_enabled
                    + "<br>"
                    + GlobalSetting.DISABLE_TOOLTIP
                )
            else:
                self.setToolTip("<nobr>" + GlobalSetting.DISABLE_TOOLTIP)
        else:
            self.setToolTip(self.hint_when_enabled)

    def setDisabled(self, new_state: bool):
        super().setDisabled(new_state)
        if new_state and not GlobalSetting.JOB_QUEUE_EMPTY:
            if self.hint_when_enabled != "":
                self.setToolTip(
                    "<nobr>"
                    + self.hint_when_enabled
                    + "<br>"
                    + GlobalSetting.DISABLE_TOOLTIP
                )
            else:
                self.setToolTip("<nobr>" + GlobalSetting.DISABLE_TOOLTIP)
        else:
            self.setToolTip(self.hint_when_enabled)

    def setToolTip(self, new_tool_tip: str):
        if self.isEnabled() or GlobalSetting.JOB_QUEUE_EMPTY:
            self.hint_when_enabled = new_tool_tip
        super().setToolTip(new_tool_tip)
