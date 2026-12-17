from PySide6.QtWidgets import QPushButton

from packages.Tabs.GlobalSetting import GlobalSetting
from packages.Tabs.SubtitleTab.Widgets.Compare.launcher import CompareLauncher
from packages.Tabs.SubtitleTab.Widgets.Compare.replace_store import (
    save_compare_decisions,
)
from packages.Widgets.WarningDialog import WarningDialog


class CompareButton(QPushButton):
    """Open the compare window with every configured batch."""

    def __init__(self, tab_index: int, parent=None):
        super().__init__("Sustitución…", parent)
        self.tab_index = tab_index
        self.setToolTip(
            "Open the substitution comparator with every batch that has\n"
            "an internal track + files. Prepare/mark replacements there."
        )
        self._launcher = CompareLauncher(self)
        self._launcher.finished_ok_signal.connect(self._on_decisions)
        self._launcher.finished_empty_signal.connect(self._on_empty)
        self._launcher.failed_signal.connect(self._on_failed)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        if not GlobalSetting.JOB_QUEUE_EMPTY:
            dialog = WarningDialog(
                window_title="Compare",
                info_message="Job queue is not empty. Finish or clear it first.",
                parent=self.window(),
            )
            dialog.execute()
            return
        # Launch with every configured batch (single window, tabs).
        self._launcher.launch(only_tab=None)

    def _refresh_tabs(self) -> None:
        parent = self.parent()
        node = parent
        for _ in range(4):
            if node is None:
                break
            if hasattr(node, "refresh_all_compare_locks"):
                node.refresh_all_compare_locks()
                return
            node = node.parent()
        if parent is not None and hasattr(parent, "refresh_compare_marking"):
            parent.refresh_compare_marking()
        if parent is not None and hasattr(parent, "update_structure_lock"):
            parent.update_structure_lock()

    def _on_decisions(self, decisions: list, tabs: list) -> None:
        stored_keys, skipped = save_compare_decisions(
            decisions or [], scope_tabs=tabs
        )
        self._refresh_tabs()
        per_batch: dict[str, int] = {}
        for key in stored_keys:
            tab = key.rsplit("||", 1)[-1]
            per_batch[tab] = per_batch.get(tab, 0) + 1
        try:
            summary = ", ".join(
                f"batch {int(tab) + 1}: {count}"
                for tab, count in sorted(per_batch.items())
            )
        except ValueError:
            summary = ", ".join(
                f"batch {tab}: {count}" for tab, count in sorted(per_batch.items())
            )
        message = (
            f"Stored {len(stored_keys)} replacements"
            + (f" ({summary})" if summary else "")
            + ".\nRebuild the queue in Mux Setting to include them."
        )
        if not stored_keys and not skipped:
            message = (
                "Substitutions cleared.\n"
                "Rebuild the queue in Mux Setting to include them."
            )
        if skipped:
            skipped_lines = "\n".join(f"- {reason}" for reason in skipped[:8])
            message += "\n\nSkipped:\n" + skipped_lines
            if len(skipped) > 8:
                message += f"\n... and {len(skipped) - 8} more."
        dialog = WarningDialog(
            window_title="Compare",
            info_message=message,
            parent=self.window(),
        )
        dialog.execute_wth_no_block()

    def _on_empty(self, message: str) -> None:
        # Review-only closes (no decisions) stay silent on purpose.
        return

    def _on_failed(self, message: str) -> None:
        dialog = WarningDialog(
            window_title="Compare",
            info_message=message,
            parent=self.window(),
        )
        dialog.execute_wth_no_block()
