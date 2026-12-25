"""Application Settings & Customization page."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from grub_helper.app_settings import AppSettings


class SettingsPage(QWidget):
    """Customize UI appearance, safety options, and universal GRUB path overrides."""

    settings_saved = Signal(AppSettings)

    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Settings & Customization")
        title.setObjectName("PageTitle")
        sub = QLabel("Customize Grub Helper appearance, safety guards, and universal distro path overrides.")
        sub.setObjectName("MutedLabel")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        hdr.addLayout(tbox)
        hdr.addStretch()

        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        hdr.addWidget(save_btn)
        root.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body_l = QVBoxLayout(body)
        body_l.setSpacing(14)

        # Appearance Card
        app_card = QFrame()
        app_card.setObjectName("Card")
        app_form = QFormLayout(app_card)
        app_form.setContentsMargins(16, 14, 16, 14)

        app_hdr = QLabel("Appearance")
        app_hdr.setObjectName("SectionTitle")
        app_form.addRow(app_hdr)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["auto", "dark", "light", "system"])
        self.theme_combo.setCurrentText(settings.ui_theme)
        app_form.addRow("UI Theme (auto = match Caelestia/Rice):", self.theme_combo)

        accent_row = QHBoxLayout()
        self.accent_edit = QLineEdit(settings.accent_color)
        pick_btn = QPushButton("Pick Color...")
        pick_btn.clicked.connect(self._pick_accent)
        accent_row.addWidget(self.accent_edit)
        accent_row.addWidget(pick_btn)
        app_form.addRow("Accent Color:", accent_row)
        body_l.addWidget(app_card)

        # Safety Card
        safe_card = QFrame()
        safe_card.setObjectName("Card")
        safe_form = QFormLayout(safe_card)
        safe_form.setContentsMargins(16, 14, 16, 14)

        safe_hdr = QLabel("Safety & Behavior")
        safe_hdr.setObjectName("SectionTitle")
        safe_form.addRow(safe_hdr)

        self.auto_backup_chk = QCheckBox("Automatically backup /etc/default/grub before applying")
        self.auto_backup_chk.setChecked(settings.auto_backup)
        safe_form.addRow(self.auto_backup_chk)

        self.confirm_diff_chk = QCheckBox("Show unified diff confirmation before applying")
        self.confirm_diff_chk.setChecked(settings.confirm_before_apply)
        safe_form.addRow(self.confirm_diff_chk)

        self.dry_run_chk = QCheckBox("Dry-Run Mode (preview commands without modifying system files)")
        self.dry_run_chk.setChecked(settings.dry_run_mode)
        safe_form.addRow(self.dry_run_chk)

        self.max_backups_spin = QSpinBox()
        self.max_backups_spin.setRange(1, 200)
        self.max_backups_spin.setValue(settings.max_backups)
        safe_form.addRow("Max Backups to Keep:", self.max_backups_spin)
        body_l.addWidget(safe_card)

        # Universal Path Overrides Card
        path_card = QFrame()
        path_card.setObjectName("Card")
        path_form = QFormLayout(path_card)
        path_form.setContentsMargins(16, 14, 16, 14)

        path_hdr = QLabel("Universal Path Overrides (Optional)")
        path_hdr.setObjectName("SectionTitle")
        path_form.addRow(path_hdr)

        self.default_grub_edit = QLineEdit(settings.custom_default_grub_path)
        self.default_grub_edit.setPlaceholderText("Auto-detected (/etc/default/grub)")
        path_form.addRow("/etc/default/grub Path:", self.default_grub_edit)

        self.grub_dir_edit = QLineEdit(settings.custom_grub_dir)
        self.grub_dir_edit.setPlaceholderText("Auto-detected (/boot/grub or /boot/grub2)")
        path_form.addRow("GRUB Directory:", self.grub_dir_edit)

        self.themes_dir_edit = QLineEdit(settings.custom_themes_dir)
        self.themes_dir_edit.setPlaceholderText("Auto-detected (/boot/grub*/themes)")
        path_form.addRow("Themes Directory:", self.themes_dir_edit)

        self.mkconfig_edit = QLineEdit(settings.custom_mkconfig_cmd)
        self.mkconfig_edit.setPlaceholderText("Auto-detected (update-grub or grub-mkconfig -o ...)")
        path_form.addRow("Update Command:", self.mkconfig_edit)

        self.backup_dir_edit = QLineEdit(settings.backup_dir)
        self.backup_dir_edit.setPlaceholderText(str(settings.resolved_backup_dir()))
        path_form.addRow("Backup Directory:", self.backup_dir_edit)
        body_l.addWidget(path_card)

        # Desktop Integration Card
        desk_card = QFrame()
        desk_card.setObjectName("Card")
        desk_l = QHBoxLayout(desk_card)
        desk_l.setContentsMargins(16, 14, 16, 14)
        desk_l.addWidget(QLabel("Install a .desktop launcher in ~/.local/share/applications/"))
        desk_l.addStretch()
        desk_btn = QPushButton("Create Desktop Shortcut")
        desk_btn.clicked.connect(self._create_desktop_entry)
        desk_l.addWidget(desk_btn)
        body_l.addWidget(desk_card)

        body_l.addStretch()
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

    def _pick_accent(self) -> None:
        color = QColorDialog.getColor(QColor(self.accent_edit.text() or "#3b82f6"), self, "Pick Accent Color")
        if color.isValid():
            self.accent_edit.setText(color.name())

    def _on_save(self) -> None:
        self._settings.ui_theme = self.theme_combo.currentText()
        self._settings.accent_color = self.accent_edit.text().strip() or "#3b82f6"
        self._settings.auto_backup = self.auto_backup_chk.isChecked()
        self._settings.confirm_before_apply = self.confirm_diff_chk.isChecked()
        self._settings.dry_run_mode = self.dry_run_chk.isChecked()
        self._settings.max_backups = self.max_backups_spin.value()
        self._settings.custom_default_grub_path = self.default_grub_edit.text().strip()
        self._settings.custom_grub_dir = self.grub_dir_edit.text().strip()
        self._settings.custom_themes_dir = self.themes_dir_edit.text().strip()
        self._settings.custom_mkconfig_cmd = self.mkconfig_edit.text().strip()
        self._settings.backup_dir = self.backup_dir_edit.text().strip()
        self._settings.save()
        self.settings_saved.emit(self._settings)
        QMessageBox.information(self, "Settings Saved", "Your settings have been saved and applied.")

    def _create_desktop_entry(self) -> None:
        exe = shutil.which("grub-helper") or f"{sys.executable} -m grub_helper"
        apps_dir = Path.home() / ".local" / "share" / "applications"
        apps_dir.mkdir(parents=True, exist_ok=True)
        desktop_file = apps_dir / "grub-helper.desktop"
        desktop_file.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Grub Helper Reimagined\n"
            "Comment=Universal GRUB2 configuration, theme, and boot entry manager\n"
            f"Exec={exe}\n"
            "Icon=preferences-system\n"
            "Categories=System;Settings;\n"
            "Terminal=false\n",
            encoding="utf-8",
        )
        QMessageBox.information(self, "Shortcut Created", f"Created {desktop_file}")
