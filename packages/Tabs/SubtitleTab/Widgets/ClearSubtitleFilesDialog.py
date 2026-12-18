from packages.Startup import GlobalIcons
from packages.Startup.I18n import tr
from packages.Widgets.YesNoDialog import YesNoDialog


class ClearSubtitleFilesDialog(YesNoDialog):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.message.setText(tr("Are you sure ?\nThis will clear all subtitle files"))
        self.setWindowTitle(tr("Clear Subtitle Files"))
        self.setWindowIcon(GlobalIcons.NoMarkIcon)

    def execute(self):
        self.exec()
