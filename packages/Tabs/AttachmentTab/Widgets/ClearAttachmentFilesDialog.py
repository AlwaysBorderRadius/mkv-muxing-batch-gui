from packages.Startup import GlobalIcons
from packages.Startup.I18n import tr
from packages.Widgets.YesNoDialog import YesNoDialog


class ClearAttachmentFilesDialog(YesNoDialog):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.message.setText(tr("Are you sure ?\nThis will clear all attachment files"))
        self.setWindowTitle(tr("Clear Attachment Files"))
        self.setWindowIcon(GlobalIcons.NoMarkIcon)

    def execute(self):
        self.exec()
