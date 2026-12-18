from dataclasses import dataclass

from packages.Startup.I18n import tr


@dataclass(frozen=True)
class MuxingParams:
    """Immutable progress payload sent across threads via Qt signals.

    Frozen dataclass (not QObject): each emit carries its own snapshot, so
    the reader thread never mutates what the GUI thread is reading. Qt
    delivers it as Signal(object) without metatype registration."""

    index: int = 0
    progress: int = 0
    error: bool = False
    message: str = tr("Muxing Done Successfully")
