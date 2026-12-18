from packages.Startup.I18n import tr
from packages.Widgets.YesNoDialog import YesNoDialog


class ReloadAudioFilesDialog(YesNoDialog):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.message.setText(
            tr(
                "Are you sure ?\nThis will reload all audio files and will affect current matching"
            )
        )
        self.setWindowTitle(tr("Change Audio Files"))

    def execute(self):
        self.exec()
