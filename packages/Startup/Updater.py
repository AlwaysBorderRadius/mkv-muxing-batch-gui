import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, Signal

UPDATE_OWNER = "AlwaysBorderRadius"
UPDATE_REPO = "mkv-muxing-batch-gui"
UPDATE_API_LATEST_URL = (
    f"https://api.github.com/repos/{UPDATE_OWNER}/{UPDATE_REPO}/releases/latest"
)
UPDATE_RELEASES_PAGE_URL = f"https://github.com/{UPDATE_OWNER}/{UPDATE_REPO}/releases"
UPDATE_REQUEST_TIMEOUT = 10

_VERSION_PART_RE = re.compile(r"\d+")

_log = logging.getLogger(__name__)


class UpdaterError(Exception):
    pass


@dataclass
class ReleaseInfo:
    tag_name: str
    html_url: str
    name: str = ""
    body: str = ""


def parse_version(text: str) -> tuple[int, ...]:
    cleaned = text.strip().lstrip("vV").split("-")[0].split("+")[0]
    parts = _VERSION_PART_RE.findall(cleaned)
    if not parts:
        raise UpdaterError(f"Unparseable version: {text!r}")
    return tuple(int(part) for part in parts)


def normalize_tag(tag: str) -> str:
    return tag.strip().casefold().lstrip("v")


def is_newer(latest: str, current: str) -> bool:
    try:
        latest_tuple = parse_version(latest)
        current_tuple = parse_version(current)
    except UpdaterError:
        return False
    length = max(len(latest_tuple), len(current_tuple))
    padded_latest = latest_tuple + (0,) * (length - len(latest_tuple))
    padded_current = current_tuple + (0,) * (length - len(current_tuple))
    return padded_latest > padded_current


def get_current_version() -> str:
    from packages.Startup.Version import RELEASE_SUFFIX, VERSION

    return f"{VERSION}{RELEASE_SUFFIX}"


def should_notify(latest_tag: str, current: str, skipped: str = "") -> bool:
    latest = normalize_tag(latest_tag)
    if not latest:
        return False
    if skipped and normalize_tag(skipped) == latest:
        return False
    return is_newer(latest, current)


def fetch_latest_release(
    api_url: str = UPDATE_API_LATEST_URL,
    timeout: int = UPDATE_REQUEST_TIMEOUT,
) -> ReleaseInfo:
    request = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "mkv-muxing-batch-gui-updater",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise UpdaterError("GitHub API rate limit reached, try again later")
        raise UpdaterError(f"GitHub API HTTP error: {e.code}")
    except urllib.error.URLError as e:
        raise UpdaterError(f"Network error: {e.reason}")
    except TimeoutError:
        raise UpdaterError("Update check timed out")
    except (ValueError, UnicodeDecodeError) as e:
        raise UpdaterError(f"Invalid response from GitHub API: {e}")
    if not isinstance(payload, dict):
        raise UpdaterError("Invalid response from GitHub API")
    tag_name = str(payload.get("tag_name") or "").strip()
    html_url = (
        str(payload.get("html_url") or "").strip() or UPDATE_RELEASES_PAGE_URL
    )
    if not tag_name:
        raise UpdaterError("Release without tag received")
    return ReleaseInfo(
        tag_name=tag_name,
        html_url=html_url,
        name=str(payload.get("name") or ""),
        body=str(payload.get("body") or ""),
    )


class UpdaterWorker(QThread):
    check_finished = Signal(object)
    check_failed = Signal(str)

    def __init__(
        self,
        api_url: str = UPDATE_API_LATEST_URL,
        timeout: int = UPDATE_REQUEST_TIMEOUT,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.api_url = api_url
        self.timeout = timeout

    def run(self) -> None:
        try:
            release = fetch_latest_release(
                api_url=self.api_url, timeout=self.timeout
            )
        except UpdaterError as e:
            _log.warning("Update check failed: %s", e)
            if not self.isInterruptionRequested():
                self.check_failed.emit(str(e))
            return
        except Exception as e:  # noqa: BLE001 - keep worker thread alive
            _log.warning("Update check failed: %s", e)
            if not self.isInterruptionRequested():
                self.check_failed.emit(str(e))
            return
        if self.isInterruptionRequested():
            return
        self.check_finished.emit(release)


class UpdateCheckController(QObject):
    """Owns one update check: parentless worker, safe against owner close.

    The worker has no QObject parent on purpose: closing the owner dialog
    mid-check only auto-disconnects these signals, the worker finishes alone
    and deletes itself. No wait() on the GUI thread, network stays off it.
    """

    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._worker: UpdaterWorker | None = None

    def is_running(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def start(
        self,
        api_url: str = UPDATE_API_LATEST_URL,
        timeout: int = UPDATE_REQUEST_TIMEOUT,
    ) -> bool:
        if self.is_running():
            return False
        self._worker = UpdaterWorker(api_url=api_url, timeout=timeout)
        self._worker.check_finished.connect(self._on_worker_ok)
        self._worker.check_failed.connect(self._on_worker_fail)
        self._worker.finished.connect(self._on_worker_done)
        # Direct cleanup too: if the owner (and this controller) is closed
        # mid-check, this connection still deletes the orphaned worker.
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.start()
        return True

    def cancel(self) -> None:
        if self.is_running() and self._worker is not None:
            self._worker.requestInterruption()

    def _on_worker_ok(self, release: ReleaseInfo) -> None:
        if self._worker is not None and self._worker.isInterruptionRequested():
            return
        self.finished.emit(release)

    def _on_worker_fail(self, message: str) -> None:
        if self._worker is not None and self._worker.isInterruptionRequested():
            return
        self.failed.emit(message)

    def _on_worker_done(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
