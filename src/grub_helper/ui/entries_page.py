"""Boot Entries Inspector, grub.cfg Editor, BLS (.conf) Editor, and Custom Entry Manager."""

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
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from grub_helper.core.boot_entries import (
    BlsEntry,
    BootEntry,
    CustomMenuEntry,
    build_custom_entry_block,
    parse_40_custom,
    parse_grub_cfg_entries,
    remove_grub_cfg_entry,
    rename_custom_entry,
    rename_grub_cfg_entry,
    serialize_40_custom,
    update_grub_cfg_entry_kernel_args,
)
from grub_helper.core.system_info import list_block_devices


class AddCustomEntryDialog(QDialog):
    """Wizard dialog to create a new GRUB custom menuentry with Partition UUID picker."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Custom Boot Entry")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("e.g. Windows 11 or Arch Custom Kernel")

        self.type_combo = QComboBox()
        self.type_combo.addItems(["Linux Kernel", "Chainloader (Windows / EFI)", "ISO Boot (Loopback)"])
        self.type_combo.currentTextChanged.connect(self._update_fields)

        self.uuid_combo = QComboBox()
        self.uuid_combo.addItem("-- Manual GRUB Root (hdX,gptY) --", "")
        for dev in list_block_devices():
            label = f" ({dev['label']})" if dev["label"] else ""
            mnt = f" [{dev['mountpoint']}]" if dev["mountpoint"] else ""
            self.uuid_combo.addItem(
                f"{dev['name']}{label}{mnt} — {dev['fstype']} {dev['size']} ({dev['uuid'][:12]}...)",
                dev["uuid"],
            )
        self.uuid_combo.currentIndexChanged.connect(self._on_uuid_changed)

        self.root_edit = QLineEdit("hd0,gpt1")
        self.kernel_edit = QLineEdit("/boot/vmlinuz-linux")
        self.initrd_edit = QLineEdit("/boot/initramfs-linux.img")
        self.args_edit = QLineEdit("quiet")
        self.chain_edit = QLineEdit("/EFI/Microsoft/Boot/bootmgfw.efi")
        self.iso_edit = QLineEdit("/boot/isos/ubuntu.iso")

        form.addRow("Entry Title:", self.title_edit)
        form.addRow("Entry Type:", self.type_combo)
        form.addRow("Partition (UUID):", self.uuid_combo)
        form.addRow("Fallback GRUB Root:", self.root_edit)
        form.addRow("Kernel Path:", self.kernel_edit)
        form.addRow("Initrd Path:", self.initrd_edit)
        form.addRow("Kernel Args:", self.args_edit)
        form.addRow("EFI Chainloader:", self.chain_edit)
        form.addRow("ISO Path:", self.iso_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._update_fields(self.type_combo.currentText())

    def _on_uuid_changed(self) -> None:
        has_uuid = bool(self.uuid_combo.currentData())
        self.root_edit.setEnabled(not has_uuid)

    def _update_fields(self, kind: str) -> None:
        is_linux = kind == "Linux Kernel"
        is_chain = kind == "Chainloader (Windows / EFI)"
        is_iso = kind == "ISO Boot (Loopback)"
        self.kernel_edit.setEnabled(is_linux)
        self.initrd_edit.setEnabled(is_linux)
        self.args_edit.setEnabled(is_linux or is_iso)
        self.chain_edit.setEnabled(is_chain)
        self.iso_edit.setEnabled(is_iso)

    def _on_accept(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "Missing Title", "Please enter a boot entry title.")
            return
        self.accept()

    def build_entry(self) -> CustomMenuEntry:
        return build_custom_entry_block(
            title=self.title_edit.text().strip(),
            entry_type=self.type_combo.currentText(),
            root_hint=self.root_edit.text().strip() or "hd0,gpt1",
            fs_uuid=str(self.uuid_combo.currentData() or ""),
            kernel_path=self.kernel_edit.text().strip(),
            initrd_path=self.initrd_edit.text().strip(),
            kernel_args=self.args_edit.text().strip(),
            chainloader_path=self.chain_edit.text().strip(),
            iso_path=self.iso_edit.text().strip(),
        )


class EntriesPage(QWidget):
    """Boot entry inspector, grub.cfg editor, BLS editor, and custom entry manager."""

    set_default_requested = Signal(str)
    reboot_once_requested = Signal(str)
    save_grub_cfg_requested = Signal(str)
    save_bls_entry_requested = Signal(object)  # BlsEntry
    grubby_set_default_requested = Signal(str)  # kernel path
    save_40_custom_requested = Signal(str, bool)  # (content, run_mkconfig)
    refresh_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cfg_text = ""
        self._cfg_dirty = False
        self._entries: list[BootEntry] = []
        self._bls_entries: list[BlsEntry] = []
        self._custom_header = ""
        self._custom_entries: list[CustomMenuEntry] = []
        self._editing_custom = False

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Boot Entries & Custom Entry Manager")
        title.setObjectName("PageTitle")
        sub = QLabel("Inspect & edit grub.cfg entries, Fedora/RHEL BLS entries, or persistent 40_custom / custom.cfg entries.")
        sub.setObjectName("MutedLabel")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        hdr.addLayout(tbox)
        hdr.addStretch()

        refresh_btn = QPushButton("Refresh Entries")
        refresh_btn.clicked.connect(self.refresh_requested.emit)
        hdr.addWidget(refresh_btn)
        root.addLayout(hdr)

        self.tabs = QTabWidget()

        # --- Tab 1: Detected Entries (grub.cfg) ---
        det_tab = QWidget()
        det_layout = QVBoxLayout(det_tab)
        det_layout.setContentsMargins(12, 12, 12, 12)
        det_layout.setSpacing(8)

        self.entries_table = QTableWidget(0, 5)
        self.entries_table.setHorizontalHeaderLabels(["Index", "Title", "Type", "Submenu", "Kernel Line"])
        self.entries_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.entries_table.setAlternatingRowColors(True)
        self.entries_table.verticalHeader().setVisible(False)
        eh = self.entries_table.horizontalHeader()
        eh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        eh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        eh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        eh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        eh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        det_layout.addWidget(self.entries_table, 1)

        det_btns = QHBoxLayout()
        self.rename_cfg_btn = QPushButton("Rename Entry")
        self.rename_cfg_btn.clicked.connect(self._on_rename_cfg_entry)
        det_btns.addWidget(self.rename_cfg_btn)

        self.edit_args_btn = QPushButton("Edit Kernel Args")
        self.edit_args_btn.clicked.connect(self._on_edit_cfg_args)
        det_btns.addWidget(self.edit_args_btn)

        self.remove_cfg_btn = QPushButton("Remove Entry")
        self.remove_cfg_btn.setObjectName("DangerButton")
        self.remove_cfg_btn.clicked.connect(self._on_remove_cfg_entry)
        det_btns.addWidget(self.remove_cfg_btn)

        self.save_cfg_btn = QPushButton("Save grub.cfg Edits")
        self.save_cfg_btn.setObjectName("PrimaryButton")
        self.save_cfg_btn.setEnabled(False)
        self.save_cfg_btn.clicked.connect(self._on_save_cfg)
        det_btns.addWidget(self.save_cfg_btn)

        det_btns.addStretch()

        self.set_default_btn = QPushButton("Set Default")
        self.set_default_btn.clicked.connect(self._on_set_default)
        det_btns.addWidget(self.set_default_btn)

        self.boot_once_btn = QPushButton("Boot Once Next Time")
        self.boot_once_btn.clicked.connect(self._on_boot_once)
        det_btns.addWidget(self.boot_once_btn)
        det_layout.addLayout(det_btns)

        self.tabs.addTab(det_tab, "Detected Entries (grub.cfg)")

        # --- Tab 2: BLS Entries (/boot/loader/entries) ---
        bls_tab = QWidget()
        bls_layout = QVBoxLayout(bls_tab)
        bls_layout.setContentsMargins(12, 12, 12, 12)
        bls_layout.setSpacing(8)

        self.bls_note = QLabel("Fedora / RHEL Boot Loader Specification entries (/boot/loader/entries/*.conf).")
        self.bls_note.setObjectName("MutedLabel")
        bls_layout.addWidget(self.bls_note)

        bls_split = QSplitter(Qt.Orientation.Horizontal)
        self.bls_list = QListWidget()
        self.bls_list.currentRowChanged.connect(self._on_bls_selected)
        bls_split.addWidget(self.bls_list)

        bls_form_w = QWidget()
        bls_form = QFormLayout(bls_form_w)
        self.bls_title_edit = QLineEdit()
        self.bls_version_lbl = QLabel("-")
        self.bls_linux_lbl = QLabel("-")
        self.bls_options_edit = QPlainTextEdit()
        self.bls_options_edit.setMaximumHeight(110)
        self.bls_options_edit.setFont(QFont("Monospace", 10))
        bls_form.addRow("Title:", self.bls_title_edit)
        bls_form.addRow("Version:", self.bls_version_lbl)
        bls_form.addRow("Kernel:", self.bls_linux_lbl)
        bls_form.addRow("Kernel Options:", self.bls_options_edit)

        bls_btns = QHBoxLayout()
        self.bls_default_btn = QPushButton("Set Default (grubby)")
        self.bls_default_btn.clicked.connect(self._on_bls_set_default)
        self.bls_save_btn = QPushButton("Save BLS Entry")
        self.bls_save_btn.setObjectName("PrimaryButton")
        self.bls_save_btn.clicked.connect(self._on_bls_save)
        bls_btns.addWidget(self.bls_default_btn)
        bls_btns.addStretch()
        bls_btns.addWidget(self.bls_save_btn)
        bls_form.addRow(bls_btns)

        bls_split.addWidget(bls_form_w)
        bls_split.setSizes([280, 580])
        bls_layout.addWidget(bls_split, 1)

        self.tabs.addTab(bls_tab, "BLS Entries (Fedora/RHEL)")

        # --- Tab 3: Custom Entry Manager (40_custom / custom.cfg) ---
        cust_tab = QWidget()
        cust_layout = QVBoxLayout(cust_tab)
        cust_layout.setContentsMargins(12, 12, 12, 12)
        cust_layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        left_box = QWidget()
        left_l = QVBoxLayout(left_box)
        left_l.setContentsMargins(0, 0, 0, 0)
        self.custom_hdr_lbl = QLabel("Custom Entries (/etc/grub.d/40_custom)")
        left_l.addWidget(self.custom_hdr_lbl)
        self.custom_list = QListWidget()
        self.custom_list.currentRowChanged.connect(self._on_custom_selected)
        left_l.addWidget(self.custom_list, 1)

        c_btns = QHBoxLayout()
        add_c = QPushButton("+ Add")
        add_c.clicked.connect(self._on_add_custom)
        ren_c = QPushButton("Rename")
        ren_c.clicked.connect(self._on_rename_custom)
        del_c = QPushButton("Remove")
        del_c.setObjectName("DangerButton")
        del_c.clicked.connect(self._on_remove_custom)
        c_btns.addWidget(add_c)
        c_btns.addWidget(ren_c)
        c_btns.addWidget(del_c)
        left_l.addLayout(c_btns)
        splitter.addWidget(left_box)

        right_box = QWidget()
        right_l = QVBoxLayout(right_box)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.addWidget(QLabel("Selected Entry Script Block"))
        self.custom_editor = QPlainTextEdit()
        self.custom_editor.setFont(QFont("Monospace", 10))
        self.custom_editor.textChanged.connect(self._on_custom_text_edited)
        right_l.addWidget(self.custom_editor, 1)
        splitter.addWidget(right_box)
        splitter.setSizes([300, 560])

        cust_layout.addWidget(splitter, 1)

        save_row = QHBoxLayout()
        self.custom_mkconfig_chk = QCheckBox("Run update-grub / grub-mkconfig after saving")
        self.custom_mkconfig_chk.setChecked(True)
        save_row.addWidget(self.custom_mkconfig_chk)
        save_row.addStretch()

        save_c_btn = QPushButton("Save Custom Entries")
        save_c_btn.setObjectName("PrimaryButton")
        save_c_btn.clicked.connect(self._on_save_40_custom)
        save_row.addWidget(save_c_btn)
        cust_layout.addLayout(save_row)

        self.tabs.addTab(cust_tab, "Custom Entries (40_custom)")
        root.addWidget(self.tabs, 1)

    def set_grub_cfg_text(self, cfg_text: str) -> None:
        self._cfg_text = cfg_text
        self._cfg_dirty = False
        self.save_cfg_btn.setEnabled(False)
        self._refresh_cfg_table()

    def _refresh_cfg_table(self) -> None:
        self._entries = parse_grub_cfg_entries(self._cfg_text) if self._cfg_text else []
        self.entries_table.setRowCount(0)
        for e in self._entries:
            row = self.entries_table.rowCount()
            self.entries_table.insertRow(row)
            for col, text in enumerate([e.index_path, e.title, e.source_hint, e.submenu, e.kernel_line]):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.entries_table.setItem(row, col, item)

    def set_bls_entries(self, entries: list[BlsEntry], uses_bls: bool) -> None:
        self._bls_entries = entries
        self.bls_list.clear()
        for e in entries:
            self.bls_list.addItem(e.title or e.path.name)
        if entries:
            self.bls_list.setCurrentRow(0)
            self.bls_note.setText(f"Found {len(entries)} BLS entries in /boot/loader/entries.")
        else:
            self.bls_note.setText(
                "No BLS entries found (normal on Arch, Debian, Ubuntu, openSUSE)."
                if not uses_bls
                else "No readable .conf files in /boot/loader/entries (may require root)."
            )
            self.bls_title_edit.clear()
            self.bls_version_lbl.setText("-")
            self.bls_linux_lbl.setText("-")
            self.bls_options_edit.clear()

    def set_custom_entries_text(self, text: str, label_path: str = "/etc/grub.d/40_custom", is_suse_cfg: bool = False) -> None:
        self.custom_hdr_lbl.setText(f"Custom Entries ({label_path})")
        self.custom_mkconfig_chk.setChecked(not is_suse_cfg)
        self._custom_header, self._custom_entries = parse_40_custom(text)
        self._refresh_custom_list()

    def _on_rename_cfg_entry(self) -> None:
        entry = self._selected_boot_entry()
        if not entry:
            return
        new_title, ok = QInputDialog.getText(self, "Rename Boot Entry", "New entry title:", text=entry.title)
        if ok and new_title.strip():
            self._cfg_text = rename_grub_cfg_entry(self._cfg_text, entry, new_title.strip())
            self._cfg_dirty = True
            self.save_cfg_btn.setEnabled(True)
            self._refresh_cfg_table()

    def _on_edit_cfg_args(self) -> None:
        entry = self._selected_boot_entry()
        if not entry or not entry.kernel_line:
            QMessageBox.information(self, "No Kernel Line", "This entry does not have a standard linux kernel line.")
            return
        parts = entry.kernel_line.split(None, 2)
        current_args = parts[2] if len(parts) > 2 else ""
        new_args, ok = QInputDialog.getText(
            self,
            "Edit Kernel Arguments",
            f"Kernel arguments for '{entry.title}':",
            text=current_args,
        )
        if ok:
            self._cfg_text = update_grub_cfg_entry_kernel_args(self._cfg_text, entry, new_args)
            self._cfg_dirty = True
            self.save_cfg_btn.setEnabled(True)
            self._refresh_cfg_table()

    def _on_remove_cfg_entry(self) -> None:
        entry = self._selected_boot_entry()
        if not entry:
            return
        reply = QMessageBox.question(
            self,
            "Remove Entry from grub.cfg",
            f"Remove '{entry.title}' from grub.cfg?\n(A backup will be created before saving.)",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._cfg_text = remove_grub_cfg_entry(self._cfg_text, entry)
            self._cfg_dirty = True
            self.save_cfg_btn.setEnabled(True)
            self._refresh_cfg_table()

    def _on_save_cfg(self) -> None:
        if self._cfg_dirty:
            self.save_grub_cfg_requested.emit(self._cfg_text)

    def _on_bls_selected(self, row: int) -> None:
        if row < 0 or row >= len(self._bls_entries):
            return
        e = self._bls_entries[row]
        self.bls_title_edit.setText(e.title)
        self.bls_version_lbl.setText(e.version or "-")
        self.bls_linux_lbl.setText(e.linux or "-")
        self.bls_options_edit.setPlainText(e.options)

    def _on_bls_save(self) -> None:
        row = self.bls_list.currentRow()
        if row < 0 or row >= len(self._bls_entries):
            return
        e = self._bls_entries[row]
        e.title = self.bls_title_edit.text().strip()
        e.options = self.bls_options_edit.toPlainText().strip()
        self.save_bls_entry_requested.emit(e)

    def _on_bls_set_default(self) -> None:
        row = self.bls_list.currentRow()
        if row < 0 or row >= len(self._bls_entries):
            return
        e = self._bls_entries[row]
        if e.linux:
            self.grubby_set_default_requested.emit(e.linux)

    def _refresh_custom_list(self) -> None:
        self.custom_list.clear()
        for entry in self._custom_entries:
            self.custom_list.addItem(entry.title)
        if self._custom_entries:
            self.custom_list.setCurrentRow(0)
        else:
            self._editing_custom = True
            self.custom_editor.clear()
            self._editing_custom = False

    def _on_custom_selected(self, row: int) -> None:
        self._editing_custom = True
        try:
            if 0 <= row < len(self._custom_entries):
                self.custom_editor.setPlainText(self._custom_entries[row].body)
            else:
                self.custom_editor.clear()
        finally:
            self._editing_custom = False

    def _on_custom_text_edited(self) -> None:
        if self._editing_custom:
            return
        row = self.custom_list.currentRow()
        if 0 <= row < len(self._custom_entries):
            self._custom_entries[row].body = self.custom_editor.toPlainText()

    def _on_add_custom(self) -> None:
        dlg = AddCustomEntryDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            entry = dlg.build_entry()
            self._custom_entries.append(entry)
            self._refresh_custom_list()
            self.custom_list.setCurrentRow(len(self._custom_entries) - 1)

    def _on_rename_custom(self) -> None:
        row = self.custom_list.currentRow()
        if row < 0 or row >= len(self._custom_entries):
            return
        current = self._custom_entries[row]
        new_title, ok = QInputDialog.getText(self, "Rename Boot Entry", "New entry title:", text=current.title)
        if ok and new_title.strip():
            self._custom_entries[row] = rename_custom_entry(current, new_title.strip())
            self._refresh_custom_list()
            self.custom_list.setCurrentRow(row)

    def _on_remove_custom(self) -> None:
        row = self.custom_list.currentRow()
        if row < 0 or row >= len(self._custom_entries):
            return
        self._custom_entries.pop(row)
        self._refresh_custom_list()

    def _on_save_40_custom(self) -> None:
        content = serialize_40_custom(self._custom_header, self._custom_entries)
        self.save_40_custom_requested.emit(content, self.custom_mkconfig_chk.isChecked())

    def _selected_boot_entry(self) -> BootEntry | None:
        row = self.entries_table.currentRow()
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def _on_set_default(self) -> None:
        entry = self._selected_boot_entry()
        if entry:
            self.set_default_requested.emit(entry.index_path)

    def _on_boot_once(self) -> None:
        entry = self._selected_boot_entry()
        if entry:
            self.reboot_once_requested.emit(entry.index_path)
