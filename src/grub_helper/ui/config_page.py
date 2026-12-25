"""GRUB Configuration Editor: Database-style structured table + Raw Text Editor."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from grub_helper.core.grub_config import GRUB_OPTION_CATALOG, GrubConfigDocument


class AddOptionDialog(QDialog):
    """Dialog to add a catalog or custom GRUB option."""

    def __init__(self, existing_keys: set[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add GRUB Option")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("-- Custom Option --", "")
        for key, spec in sorted(GRUB_OPTION_CATALOG.items()):
            if key not in existing_keys:
                self.preset_combo.addItem(f"{key} ({spec.category})", key)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)

        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("e.g. GRUB_TIMEOUT or GRUB_MY_CUSTOM_VAR")
        self.val_edit = QLineEdit()
        self.val_edit.setPlaceholderText("Value")
        self.desc_label = QLabel("Select a preset from the catalog or type any custom key.")
        self.desc_label.setWordWrap(True)
        self.desc_label.setObjectName("MutedLabel")

        form.addRow("Preset:", self.preset_combo)
        form.addRow("Option Key:", self.key_edit)
        form.addRow("Value:", self.val_edit)
        form.addRow("Info:", self.desc_label)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_preset_changed(self) -> None:
        key = self.preset_combo.currentData()
        if not key:
            self.key_edit.clear()
            self.val_edit.clear()
            self.desc_label.setText("Enter any custom KEY=VALUE pair.")
            return
        spec = GRUB_OPTION_CATALOG[key]
        self.key_edit.setText(spec.key)
        self.val_edit.setText(spec.default_hint)
        self.desc_label.setText(spec.description)

    def _validate_and_accept(self) -> None:
        key = self.key_edit.text().strip()
        if not key or "=" in key or " " in key:
            QMessageBox.warning(self, "Invalid Key", "Option key must be non-empty without spaces or '='.")
            return
        self.accept()

    def result_pair(self) -> tuple[str, str]:
        return self.key_edit.text().strip(), self.val_edit.text()


class DiffPreviewDialog(QDialog):
    """Modal showing unified diff before applying changes."""

    def __init__(self, diff_text: str, command_display: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review Changes Before Applying")
        self.resize(760, 480)
        layout = QVBoxLayout(self)

        info = QLabel(f"Pending changes to /etc/default/grub (and update command: {command_display}):")
        info.setWordWrap(True)
        layout.addWidget(info)

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setFont(QFont("Monospace", 10))
        view.setPlainText(diff_text or "(No textual changes to /etc/default/grub)")
        layout.addWidget(view)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ConfigPage(QWidget):
    """Database-style table editor + Raw text editor for /etc/default/grub."""

    apply_requested = Signal(str, bool)  # (new_text, run_mkconfig)
    reload_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._doc = GrubConfigDocument()
        self._original_text = ""
        self._syncing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        # Header
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("GRUB Configuration Editor")
        title.setObjectName("PageTitle")
        sub = QLabel("Edit options in database-style table view or switch to the built-in raw text editor.")
        sub.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        header.addLayout(title_box)
        header.addStretch()

        self.reload_btn = QPushButton("Reload from Disk")
        self.reload_btn.clicked.connect(self.reload_requested.emit)
        header.addWidget(self.reload_btn)
        root.addLayout(header)

        # Tabs
        self.tabs = QTabWidget()

        # --- Tab 1: Database-style Editor ---
        db_tab = QWidget()
        db_layout = QVBoxLayout(db_tab)
        db_layout.setContentsMargins(12, 12, 12, 12)
        db_layout.setSpacing(10)

        filter_bar = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter options by key, value, or description...")
        self.search_edit.textChanged.connect(self._apply_filter)
        filter_bar.addWidget(self.search_edit, 1)

        self.cat_combo = QComboBox()
        self.cat_combo.addItem("All Categories")
        for cat in sorted({s.category for s in GRUB_OPTION_CATALOG.values()} | {"Custom"}):
            self.cat_combo.addItem(cat)
        self.cat_combo.currentTextChanged.connect(self._apply_filter)
        filter_bar.addWidget(self.cat_combo)

        self.add_btn = QPushButton("+ Add Option")
        self.add_btn.clicked.connect(self._add_option)
        filter_bar.addWidget(self.add_btn)

        self.remove_btn = QPushButton("Remove Selected")
        self.remove_btn.clicked.connect(self._remove_selected)
        filter_bar.addWidget(self.remove_btn)
        db_layout.addLayout(filter_bar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Enabled", "Option Key", "Value", "Category", "Description"])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._on_table_item_changed)
        db_layout.addWidget(self.table)

        self.tabs.addTab(db_tab, "Database View (Structured)")

        # --- Tab 2: Built-in Raw Text Editor ---
        raw_tab = QWidget()
        raw_layout = QVBoxLayout(raw_tab)
        raw_layout.setContentsMargins(12, 12, 12, 12)
        raw_note = QLabel("Direct editor for /etc/default/grub. Changes sync with Database View when switching tabs.")
        raw_note.setObjectName("MutedLabel")
        raw_layout.addWidget(raw_note)

        self.raw_editor = QPlainTextEdit()
        self.raw_editor.setFont(QFont("Monospace", 11))
        raw_layout.addWidget(self.raw_editor)
        self.tabs.addTab(raw_tab, "Raw Config Editor")
        self.tabs.currentChanged.connect(self._on_tab_changed)

        root.addWidget(self.tabs, 1)

        # Bottom Apply Bar
        bottom = QHBoxLayout()
        self.mkconfig_check = QCheckBox("Run update-grub / grub-mkconfig after saving")
        self.mkconfig_check.setChecked(True)
        bottom.addWidget(self.mkconfig_check)
        bottom.addStretch()

        self.diff_btn = QPushButton("Preview Diff")
        self.diff_btn.clicked.connect(self._preview_diff)
        bottom.addWidget(self.diff_btn)

        self.apply_btn = QPushButton("Apply Changes")
        self.apply_btn.setObjectName("PrimaryButton")
        self.apply_btn.clicked.connect(self._emit_apply)
        bottom.addWidget(self.apply_btn)
        root.addLayout(bottom)

    def load_document(self, text: str) -> None:
        self._original_text = text
        self._doc = GrubConfigDocument.parse(text)
        self._syncing = True
        try:
            self.raw_editor.setPlainText(text)
            self._populate_table()
        finally:
            self._syncing = False

    def current_text(self) -> str:
        if self.tabs.currentIndex() == 1:
            return self.raw_editor.toPlainText()
        return self._doc.to_text()

    def _populate_table(self) -> None:
        self.table.setRowCount(0)
        for entry in self._doc.entries:
            row = self.table.rowCount()
            self.table.insertRow(row)

            # Col 0: Enabled checkbox
            chk_item = QTableWidgetItem()
            chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            chk_item.setCheckState(Qt.CheckState.Checked if entry.enabled else Qt.CheckState.Unchecked)
            self.table.setItem(row, 0, chk_item)

            # Col 1: Key (read-only)
            key_item = QTableWidgetItem(entry.key)
            key_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            key_item.setFont(QFont("Monospace", 10))
            self.table.setItem(row, 1, key_item)

            # Col 2: Value (editable)
            val_item = QTableWidgetItem(entry.value)
            val_item.setFont(QFont("Monospace", 10))
            self.table.setItem(row, 2, val_item)

            spec = entry.spec
            cat_text = spec.category if spec else "Custom"
            desc_text = spec.description if spec else "Custom / distribution-specific option."

            cat_item = QTableWidgetItem(cat_text)
            cat_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 3, cat_item)

            desc_item = QTableWidgetItem(desc_text)
            desc_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 4, desc_item)

        self._apply_filter()

    def _apply_filter(self) -> None:
        query = self.search_edit.text().strip().lower()
        cat_filter = self.cat_combo.currentText()

        for row in range(self.table.rowCount()):
            key = (self.table.item(row, 1).text() if self.table.item(row, 1) else "").lower()
            val = (self.table.item(row, 2).text() if self.table.item(row, 2) else "").lower()
            cat = self.table.item(row, 3).text() if self.table.item(row, 3) else ""
            desc = (self.table.item(row, 4).text() if self.table.item(row, 4) else "").lower()

            matches_cat = cat_filter == "All Categories" or cat == cat_filter
            matches_q = not query or query in key or query in val or query in desc
            self.table.setRowHidden(row, not (matches_cat and matches_q))

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing:
            return
        row = item.row()
        key_item = self.table.item(row, 1)
        val_item = self.table.item(row, 2)
        chk_item = self.table.item(row, 0)
        if not key_item or not val_item or not chk_item:
            return
        key = key_item.text()
        enabled = chk_item.checkState() == Qt.CheckState.Checked
        self._doc.set_entry(key, val_item.text(), enabled=enabled)

    def _on_tab_changed(self, index: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            if index == 1:
                self.raw_editor.setPlainText(self._doc.to_text())
            else:
                self._doc = GrubConfigDocument.parse(self.raw_editor.toPlainText())
                self._populate_table()
        finally:
            self._syncing = False

    def _add_option(self) -> None:
        existing = {e.key for e in self._doc.entries}
        dlg = AddOptionDialog(existing, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            key, val = dlg.result_pair()
            self._doc.set_entry(key, val, enabled=True)
            self._syncing = True
            try:
                self._populate_table()
                self.raw_editor.setPlainText(self._doc.to_text())
            finally:
                self._syncing = False

    def _remove_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        if not rows:
            return
        for row in rows:
            key_item = self.table.item(row, 1)
            if key_item:
                self._doc.remove_entry(key_item.text())
        self._syncing = True
        try:
            self._populate_table()
            self.raw_editor.setPlainText(self._doc.to_text())
        finally:
            self._syncing = False

    def _preview_diff(self) -> None:
        text = self.current_text()
        doc = GrubConfigDocument.parse(text) if self.tabs.currentIndex() == 1 else self._doc
        diff = doc.unified_diff(self._original_text)
        dlg = DiffPreviewDialog(diff, "update-grub / grub-mkconfig", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.apply_requested.emit(text, self.mkconfig_check.isChecked())

    def _emit_apply(self) -> None:
        self.apply_requested.emit(self.current_text(), self.mkconfig_check.isChecked())
