import json
import logging
import os
import re
import ssl
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Protocol
from xml.etree import ElementTree

try:
    import certifi
except ImportError:
    certifi = None  # type: ignore[no-redef]
from PySide6.QtCore import QObject, QThread, Signal

from packages.Startup.I18n import tr

UPDATE_OWNER = "AlwaysBorderRadius"
UPDATE_REPO = "mkv-muxing-batch-gui"
UPDATE_API_LATEST_URL = (
    f"https://api.github.com/repos/{UPDATE_OWNER}/{UPDATE_REPO}/releases/latest"
)
UPDATE_RELEASES_PAGE_URL = f"https://github.com/{UPDATE_OWNER}/{UPDATE_REPO}/releases"
UPDATE_REQUEST_TIMEOUT = 10
TOOL_VERSION_CHECK_URL = "https://mkvtoolnix.download/latest-release.xml"
TOOL_DOWNLOAD_PAGE_URL = "https://mkvtoolnix.download/downloads.html"
TOOLS_CHECK_INTERVAL_DAYS = 7

_VERSION_PART_RE = re.compile(r"\d+")


def _certifi_bundle() -> str:
    if certifi is None:
        return ""
    try:
        bundle_path = certifi.where()
    except Exception:  # noqa: BLE001 - any certifi issue means fallback below
        return ""
    if not os.path.isfile(bundle_path):
        return ""
    return bundle_path


_CERTIFI_BUNDLE = _certifi_bundle()

_log = logging.getLogger(__name__)
_ssl_context: ssl.SSLContext | None = None
_ssl_context_lock = threading.Lock()


def get_ssl_context() -> ssl.SSLContext:
    """Shared context, certifi bundle when available, system store fallback.

    The default OpenSSL store on some machines cannot build a path for
    hosts using the new ISRG hierarchy (e.g. mkvtoolnix.download), while
    browsers succeed. Pinning certifi keeps all update checks consistent.
    Never disables verification: worst case is the system default context.
    """
    global _ssl_context
    with _ssl_context_lock:
        if _ssl_context is None:
            if _CERTIFI_BUNDLE:
                _ssl_context = ssl.create_default_context(cafile=_CERTIFI_BUNDLE)
            else:
                _log.warning("certifi bundle missing, using system TLS store")
                _ssl_context = ssl.create_default_context()
        return _ssl_context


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
        raise UpdaterError(tr("Unparseable version: {version!r}", version=text))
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
        with urllib.request.urlopen(
            request, timeout=timeout, context=get_ssl_context()
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise UpdaterError(tr("GitHub API rate limit reached, try again later"))
        raise UpdaterError(tr("GitHub API HTTP error: {code}", code=e.code))
    except urllib.error.URLError as e:
        raise UpdaterError(tr("Network error: {reason}", reason=e.reason))
    except TimeoutError:
        raise UpdaterError(tr("Update check timed out"))
    except (ValueError, UnicodeDecodeError) as e:
        raise UpdaterError(tr("Invalid response from GitHub API: {error}", error=e))
    if not isinstance(payload, dict):
        raise UpdaterError(tr("Invalid response from GitHub API"))
    tag_name = str(payload.get("tag_name") or "").strip()
    html_url = str(payload.get("html_url") or "").strip() or UPDATE_RELEASES_PAGE_URL
    if not tag_name:
        raise UpdaterError(tr("Release without tag received"))
    return ReleaseInfo(
        tag_name=tag_name,
        html_url=html_url,
        name=str(payload.get("name") or ""),
        body=str(payload.get("body") or ""),
    )


@dataclass
class ToolUpdateInfo:
    running: str
    available: str
    download_url: str


_MKVMERGE_VERSION_RE = re.compile(r"\bv([\d.]+)")


def parse_mkvmerge_version(text: str) -> str:
    match = _MKVMERGE_VERSION_RE.search(text or "")
    if not match:
        return ""
    return match.group(1)


def parse_tool_latest_xml(text: str) -> tuple[str, str]:
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as e:
        raise UpdaterError(
            tr("Invalid response from MKVToolNix version check: {error}", error=e)
        )
    latest = root.find("latest-source")
    if latest is None:
        raise UpdaterError(tr("Invalid response from MKVToolNix version check"))
    version = (latest.findtext("version") or "").strip()
    url = (latest.findtext("url") or "").strip() or TOOL_DOWNLOAD_PAGE_URL
    if not version:
        raise UpdaterError(tr("Invalid response from MKVToolNix version check"))
    return version, url


def fetch_tool_info(
    running_version: str,
    url: str = TOOL_VERSION_CHECK_URL,
    timeout: int = UPDATE_REQUEST_TIMEOUT,
) -> ToolUpdateInfo:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "mkv-muxing-batch-gui-updater"},
    )
    try:
        with urllib.request.urlopen(
            request, timeout=timeout, context=get_ssl_context()
        ) as response:
            payload = response.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise UpdaterError(tr("MKVToolNix check HTTP error: {code}", code=e.code))
    except urllib.error.URLError as e:
        raise UpdaterError(tr("Network error: {reason}", reason=e.reason))
    except TimeoutError:
        raise UpdaterError(tr("MKVToolNix check timed out"))
    except (ValueError, UnicodeDecodeError) as e:
        raise UpdaterError(
            tr("Invalid response from MKVToolNix version check: {error}", error=e)
        )
    available, download_url = parse_tool_latest_xml(payload)
    return ToolUpdateInfo(
        running=running_version, available=available, download_url=download_url
    )


def should_tools_notify(info: ToolUpdateInfo, skipped: str = "") -> bool:
    latest = normalize_tag(info.available)
    if not latest:
        return False
    if skipped and normalize_tag(skipped) == latest:
        return False
    return is_newer(info.available, info.running)


def today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def tools_check_due(
    last_check: str, interval_days: int = TOOLS_CHECK_INTERVAL_DAYS
) -> bool:
    last = (last_check or "").strip()
    if not last:
        return True
    try:
        last_date = date.fromisoformat(last)
    except ValueError:
        return True
    return (datetime.now(timezone.utc).date() - last_date).days >= interval_days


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
            release = fetch_latest_release(api_url=self.api_url, timeout=self.timeout)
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


class MkvToolNixWorker(QThread):
    check_finished = Signal(object)
    check_failed = Signal(str)

    def __init__(
        self,
        running_version: str,
        url: str = TOOL_VERSION_CHECK_URL,
        timeout: int = UPDATE_REQUEST_TIMEOUT,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.running_version = running_version
        self.url = url
        self.timeout = timeout

    def run(self) -> None:
        if not self.running_version:
            _log.warning("MKVToolNix check skipped: unknown running version")
            if not self.isInterruptionRequested():
                self.check_failed.emit(tr("Could not determine MKVToolNix version"))
            return
        try:
            info = fetch_tool_info(
                running_version=self.running_version,
                url=self.url,
                timeout=self.timeout,
            )
        except UpdaterError as e:
            _log.warning("MKVToolNix check failed: %s", e)
            if not self.isInterruptionRequested():
                self.check_failed.emit(str(e))
            return
        except Exception as e:  # noqa: BLE001 - keep worker thread alive
            _log.warning("MKVToolNix check failed: %s", e)
            if not self.isInterruptionRequested():
                self.check_failed.emit(str(e))
            return
        if self.isInterruptionRequested():
            return
        self.check_finished.emit(info)


class CheckWorker(Protocol):
    """Structural type for update workers run by UpdateCheckController."""

    check_finished: Signal
    check_failed: Signal
    finished: Signal

    def start(self) -> None: ...
    def isRunning(self) -> bool: ...
    def isInterruptionRequested(self) -> bool: ...
    def requestInterruption(self) -> None: ...
    def deleteLater(self) -> None: ...


class UpdateCheckController(QObject):
    """Owns one update check: parentless worker, safe against owner close.

    The worker has no QObject parent on purpose: closing the owner dialog
    mid-check only auto-disconnects these signals, the worker finishes alone
    and deletes itself. No wait() on the GUI thread, network stays off it.
    Accepts any worker matching CheckWorker (duck-typed signals).
    """

    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._worker: CheckWorker | None = None

    def is_running(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def start(
        self,
        api_url: str = UPDATE_API_LATEST_URL,
        timeout: int = UPDATE_REQUEST_TIMEOUT,
    ) -> bool:
        return self.start_worker(UpdaterWorker(api_url=api_url, timeout=timeout))

    def start_worker(self, worker: CheckWorker) -> bool:
        if self.is_running():
            return False
        self._worker = worker
        worker.check_finished.connect(self._on_worker_ok)
        worker.check_failed.connect(self._on_worker_fail)
        worker.finished.connect(self._on_worker_done)
        # Direct cleanup: if the owner (and this controller) is closed
        # mid-check, this connection still deletes the orphaned worker.
        worker.finished.connect(worker.deleteLater)
        worker.start()
        return True

    def cancel(self) -> None:
        if self.is_running() and self._worker is not None:
            self._worker.requestInterruption()

    def _on_worker_ok(self, result: object) -> None:
        if self._worker is not None and self._worker.isInterruptionRequested():
            return
        self.finished.emit(result)

    def _on_worker_fail(self, message: str) -> None:
        if self._worker is not None and self._worker.isInterruptionRequested():
            return
        self.failed.emit(message)

    def _on_worker_done(self) -> None:
        self._worker = None


@dataclass
class CombinedResult:
    app_release: ReleaseInfo | None = None
    app_error: str = ""
    tools_info: ToolUpdateInfo | None = None
    tools_error: str = ""


class CombinedUpdateCheck(QObject):
    """Runs app + tools checks in parallel with a single done signal.

    Owners connect done once and branch on the result fields; per-component
    status text, skip persistence and the combined dialog stay in the UI.
    """

    done = Signal(object)  # CombinedResult

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app = UpdateCheckController(self)
        self._tools = UpdateCheckController(self)
        self._app.finished.connect(self._on_app_ok)
        self._app.failed.connect(self._on_app_fail)
        self._tools.finished.connect(self._on_tools_ok)
        self._tools.failed.connect(self._on_tools_fail)
        self._result = CombinedResult()
        self._pending: set[str] = set()

    def is_running(self) -> bool:
        return self._app.is_running() or self._tools.is_running()

    def start(self, include_tools: bool, tool_version: str = "") -> bool:
        if self.is_running():
            return False
        self._result = CombinedResult()
        self._pending = set()
        if self._app.start():
            self._pending.add("app")
        else:
            self._result.app_error = tr("Could not start update check")
        if include_tools and tool_version:
            if self._tools.start_worker(MkvToolNixWorker(tool_version)):
                self._pending.add("tools")
            else:
                self._result.tools_error = tr("Could not start update check")
        if not self._pending:
            self.done.emit(self._result)
        return True

    def cancel(self) -> None:
        self._app.cancel()
        self._tools.cancel()

    def _store(self, key: str) -> None:
        self._pending.discard(key)
        if not self._pending:
            self.done.emit(self._result)

    def _on_app_ok(self, release: ReleaseInfo) -> None:
        self._result.app_release = release
        self._store("app")

    def _on_app_fail(self, message: str) -> None:
        self._result.app_error = message
        self._store("app")

    def _on_tools_ok(self, info: ToolUpdateInfo) -> None:
        self._result.tools_info = info
        self._store("tools")

    def _on_tools_fail(self, message: str) -> None:
        self._result.tools_error = message
        self._store("tools")
