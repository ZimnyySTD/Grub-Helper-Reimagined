"""Backups & Rollback Manager page."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from grub_helper.core.backup_manager import BackupManager, BackupRecord


class BackupsPage(QWidget):
    """View, diff, create, restore, and delete GRUB configuration backups."""

    create_backup_requested = Signal()
    restore_backup_requested = Signal(str)  # restored /etc/default/grub content

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._manager: BackupManager | None = None
        self._current_grub_path: Path = Path("/etc/default/grub")
        self._records: list[BackupRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Backups & Rollback")
        title.setObjectName("PageTitle")
        sub = QLabel("Snapshots are automatically created before applying changes. Compare diffs or restore anytime.")
        sub.setObjectName("MutedLabel")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        hdr.addLayout(tbox)
        hdr.addStretch()

        create_btn = QPushButton("Create Backup Now")
        create_btn.setObjectName("PrimaryButton")
        create_btn.clicked.connect(self.create_backup_requested.emit)
        hdr.addWidget(create_btn)
        root.addLayout(hdr)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(0, 0, 0, 0)
        left_l.addWidget(QLabel("Saved Snapshots"))
        self.backup_list = QListWidget()
        self.backup_list.currentRowChanged.connect(self._on_selected)
        left_l.addWidget(self.backup_list, 1)

        btns = QHBoxLayout()
        restore_btn = QPushButton("Restore Selected")
        restore_btn.setObjectName("PrimaryButton")
        restore_btn.clicked.connect(self._on_restore)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._on_delete)
        btns.addWidget(restore_btn)
        btns.addWidget(del_btn)
        left_l.addLayout(btns)
        splitter.addWidget(left)

        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.addWidget(QLabel("Diff vs Current /etc/default/grub"))
        self.diff_view = QPlainTextEdit()
        self.diff_view.setReadOnly(True)
        self.diff_view.setFont(QFont("Monospace", 10))
        right_l.addWidget(self.diff_view, 1)
        splitter.addWidget(right)
        splitter.setSizes([320, 580])

        root.addWidget(splitter, 1)

    def refresh(self, manager: BackupManager, current_grub_path: Path) -> None:
        self._manager = manager
        self._current_grub_path = current_grub_path
        self._records = manager.list_backups()
        self.backup_list.clear()
        for rec in self._records:
            self.backup_list.addItem(QListWidgetItem(f"{rec.label}  ({rec.created_at or rec.id})"))
        if self._records:
            self.backup_list.setCurrentRow(0)
        else:
            self.diff_view.setPlainText("No backups yet.")

    def _on_selected(self, row: int) -> None:
        if not self._manager or row < 0 or row >= len(self._records):
            self.diff_view.clear()
            return
        rec = self._records[row]
        filename = self._current_grub_path.name
        diff = self._manager.diff_against_current(rec, filename, self._current_grub_path)
        if not diff.strip():
            content = self._manager.read_backup_file(rec, filename) or ""
            self.diff_view.setPlainText("(Identical to current file)\n\n" + content)
        else:
            self.diff_view.setPlainText(diff)

    def _on_restore(self) -> None:
        row = self.backup_list.currentRow()
        if not self._manager or row < 0 or row >= len(self._records):
            return
        rec = self._records[row]
        content = self._manager.read_backup_file(rec, self._current_grub_path.name)
        if content is None:
            QMessageBox.warning(self, "Missing File", f"Backup does not contain {self._current_grub_path.name}.")
            return
        reply = QMessageBox.question(
            self,
            "Restore Backup",
            f"Restore '{rec.label}' to {self._current_grub_path} and regenerate grub.cfg?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.restore_backup_requested.emit(content)

    def _on_delete(self) -> None:
        row = self.backup_list.currentRow()
        if not self._manager or row < 0 or row >= len(self._records):
            return
        rec = self._records[row]
        self._manager.delete_backup(rec)
        self.refresh(self._manager, self._current_grub_path)
