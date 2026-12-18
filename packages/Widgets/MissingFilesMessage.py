from PySide6.QtWidgets import QMessageBox

from packages.Startup.I18n import tr


class MissingFilesMessage(QMessageBox):
    def __init__(self, error_message):
        super().__init__()
        self.setIcon(QMessageBox.Icon.Critical)
        self.setText(tr("Missing Files"))
        self.setInformativeText(error_message)
        self.setWindowTitle(tr("Error"))

    def execute(self):
        self.exec()
