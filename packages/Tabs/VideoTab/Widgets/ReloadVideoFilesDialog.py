from packages.Startup.I18n import tr
from packages.Widgets.YesNoDialog import YesNoDialog


class ReloadVideoFilesDialog(YesNoDialog):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.message.setText(
            tr(
                "Are you sure ?\nThis will reload all video files and will affect Matching in other tabs"
            )
        )
        self.setWindowTitle(tr("Change Video Files"))

    def execute(self):
        self.exec()
