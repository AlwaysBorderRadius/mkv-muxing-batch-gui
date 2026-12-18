from PySide6.QtWidgets import QLineEdit

from packages.Startup.FileTitle import normalize_file_title_custom_text
from packages.Startup.I18n import tr
from packages.Startup.Options import Options, save_options
from packages.Tabs.GlobalSetting import GlobalSetting


class FileTitleCustomLineEdit(QLineEdit):
    def __init__(self):
        super().__init__()
        self.setText(normalize_file_title_custom_text(Options.File_Title_Custom_Text))
        GlobalSetting.MUX_SETTING_FILE_TITLE_CUSTOM_TEXT = self.text()
        self.setPlaceholderText(tr("Custom File Title"))
        self.setClearButtonEnabled(True)
        self.textChanged.connect(self.custom_text_changed)
        self.editingFinished.connect(self.save_custom_text)

    def custom_text_changed(self, new_text):
        Options.File_Title_Custom_Text = new_text
        GlobalSetting.MUX_SETTING_FILE_TITLE_CUSTOM_TEXT = new_text

    def save_custom_text(self):
        save_options()
