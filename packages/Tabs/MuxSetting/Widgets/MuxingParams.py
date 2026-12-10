from PySide6.QtCore import QObject


class MuxingParams(QObject):
    """Progress payload sent across threads via Qt signals.

    QObject (not a plain class) so Shiboken can pass it queued between the
    log-reader threads and the GUI thread without copy-convert errors."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.index = 0
        self.progress = 0
        self.error = False
        self.message = "Muxing Done Successfully"
