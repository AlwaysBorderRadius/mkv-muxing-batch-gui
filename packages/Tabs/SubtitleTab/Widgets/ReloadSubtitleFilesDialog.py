from packages.Startup.I18n import tr
from packages.Widgets.YesNoDialog import YesNoDialog


class ReloadSubtitleFilesDialog(YesNoDialog):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.message.setText(
            tr(
                "Are you sure ?\nThis will reload all subtitle files and will affect current matching"
            )
        )
        self.setWindowTitle(tr("Change Subtitle Files"))

    def execute(self):
        self.exec()
