from PySide6.QtWidgets import QCheckBox

from packages.Tabs.GlobalSetting import GlobalSetting


class HintCheckBox(QCheckBox):
    """QCheckBox with queue-aware tooltip handling, shared by the new
    attachment/subtitle option checkboxes. queue_enabled mirrors the
    JOB_QUEUE_EMPTY state; extra_hint appends a requirement note."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.hint_when_enabled = ""
        self.hint_extra = ""
        self.queue_enabled = True

    def base_tooltip(self) -> str:
        tool_tip = self.hint_when_enabled
        if self.hint_extra:
            tool_tip += self.hint_extra
        elif not self.queue_enabled and not GlobalSetting.JOB_QUEUE_EMPTY:
            tool_tip += "<br>" + GlobalSetting.DISABLE_TOOLTIP
        return tool_tip

    def refresh_enabled_state(self):
        super().setToolTip(self.base_tooltip())

    def setEnabled(self, new_state: bool):
        self.queue_enabled = bool(new_state)
        super().setEnabled(new_state)
        self.refresh_enabled_state()

    def setDisabled(self, new_state: bool):
        self.queue_enabled = not new_state
        super().setDisabled(new_state)
        self.refresh_enabled_state()

    def setToolTip(self, new_tool_tip: str):
        if self.isEnabled() or GlobalSetting.JOB_QUEUE_EMPTY:
            self.hint_when_enabled = new_tool_tip
        super().setToolTip(new_tool_tip)
