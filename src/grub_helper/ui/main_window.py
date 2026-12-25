"""Main application window with sidebar navigation, live rice theme watcher, and backend orchestration."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from grub_helper.app_settings import AppSettings
from grub_helper.core.backup_manager import BackupManager
from grub_helper.core.boot_entries import (
    BlsEntry,
    discover_bls_entries,
    save_40_custom_and_update,
    save_bls_entry,
    save_grub_cfg,
)
from grub_helper.core.grub_config import GrubConfigDocument
from grub_helper.core.privilege import CommandResult, run_single_command, write_file_and_mkconfig
from grub_helper.core.system_info import SystemInfo, detect_system_info
from grub_helper.core.theme_manager import (
    GrubThemeInfo,
    install_theme_to_system,
    replace_theme_background,
    save_theme_txt,
    uninstall_theme_from_system,
)
from grub_helper.ui.backups_page import BackupsPage
from grub_helper.ui.config_page import ConfigPage, DiffPreviewDialog
from grub_helper.ui.dashboard_page import DashboardPage
from grub_helper.ui.entries_page import EntriesPage
from grub_helper.ui.settings_page import SettingsPage
from grub_helper.ui.styles import apply_app_theme
from grub_helper.ui.theme_sync import detect_rice_palette, watchable_theme_paths
from grub_helper.ui.themes_page import ThemesPage


class CommandOutputDialog(QDialog):
    """Displays stdout/stderr from a privileged GRUB operation."""

    def __init__(self, title: str, result: CommandResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(700, 420)
        layout = QVBoxLayout(self)

        status = "Success" if result.ok else f"Failed (exit code {result.returncode})"
        if result.dry_run:
            status += " [DRY RUN]"
        lbl = QLabel(f"<b>Status:</b> {status}")
        layout.addWidget(lbl)

        log = QPlainTextEdit()
        log.setReadOnly(True)
        log.setFont(QFont("Monospace", 10))
        combined = ""
        if result.stdout.strip():
            combined += "--- STDOUT ---\n" + result.stdout.strip() + "\n\n"
        if result.stderr.strip():
            combined += "--- STDERR ---\n" + result.stderr.strip() + "\n"
        log.setPlainText(combined or "(No output)")
        layout.addWidget(log)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class MainWindow(QMainWindow):
    """Top-level Grub Helper window."""

    def __init__(self, settings: AppSettings) -> None:
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Grub Helper Reimagined — Universal GRUB2 Manager")
        self.resize(1180, 760)

        self.sys_info: SystemInfo = detect_system_info(settings)
        self.backup_mgr = BackupManager(settings.resolved_backup_dir(), settings.max_backups)
        self._grub_text = ""
        self._doc: GrubConfigDocument | None = None
        self._rice_source = ""

        # Live watcher for Caelestia / Matugen / Pywal / GTK / KDE theme changes
        self._theme_watcher = QFileSystemWatcher(self)
        watch_paths = watchable_theme_paths()
        if watch_paths:
            self._theme_watcher.addPaths(watch_paths)
        self._theme_watcher.fileChanged.connect(self._on_rice_file_changed)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 18, 14, 18)
        sb_layout.setSpacing(6)

        brand = QLabel("Grub Helper\nReimagined")
        brand.setStyleSheet("font-size: 17px; font-weight: 700; padding: 4px 6px;")
        sb_layout.addWidget(brand)

        self.dry_badge = QLabel("DRY-RUN MODE")
        self.dry_badge.setObjectName("BadgeWarn")
        self.dry_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dry_badge.setVisible(self.settings.dry_run_mode)
        sb_layout.addWidget(self.dry_badge)
        sb_layout.addSpacing(8)

        self._nav_buttons: dict[str, QPushButton] = {}
        nav_items = [
            ("dashboard", "Dashboard"),
            ("config", "GRUB Config"),
            ("themes", "Themes"),
            ("entries", "Boot Entries"),
            ("backups", "Backups"),
            ("settings", "Settings"),
        ]
        for key, label in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.clicked.connect(lambda _=False, k=key: self.navigate_to(k))
            sb_layout.addWidget(btn)
            self._nav_buttons[key] = btn

        sb_layout.addStretch()
        self.os_footer = QLabel("")
        self.os_footer.setObjectName("MutedLabel")
        self.os_footer.setWordWrap(True)
        sb_layout.addWidget(self.os_footer)

        main_layout.addWidget(sidebar)

        # Pages
        self.stack = QStackedWidget()
        self.dashboard_page = DashboardPage()
        self.config_page = ConfigPage()
        self.themes_page = ThemesPage()
        self.entries_page = EntriesPage()
        self.backups_page = BackupsPage()
        self.settings_page = SettingsPage(self.settings)

        self._page_map = {
            "dashboard": self.dashboard_page,
            "config": self.config_page,
            "themes": self.themes_page,
            "entries": self.entries_page,
            "backups": self.backups_page,
            "settings": self.settings_page,
        }
        for page in self._page_map.values():
            self.stack.addWidget(page)

        main_layout.addWidget(self.stack, 1)

        self._connect_signals()
        self._refresh_rice_label()
        self.reload_all()
        self.navigate_to("dashboard")

    def _refresh_rice_label(self) -> None:
        if self.settings.ui_theme == "auto":
            pal = detect_rice_palette()
            self._rice_source = pal.source_name if pal else "System default"
        else:
            self._rice_source = f"Manual ({self.settings.ui_theme})"

    def _on_rice_file_changed(self, path: str) -> None:
        if path not in self._theme_watcher.files() and Path(path).exists():
            self._theme_watcher.addPath(path)
        if self.settings.ui_theme == "auto":
            app = QApplication.instance()
            if isinstance(app, QApplication):
                pal = apply_app_theme(app, "auto", self.settings.accent_color)
                self._rice_source = pal.source_name if pal else "System default"
                self.dashboard_page.update_data(self.sys_info, self._doc, self.settings.dry_run_mode, self._rice_source)

    def _connect_signals(self) -> None:
        self.dashboard_page.navigate_requested.connect(self.navigate_to)
        self.dashboard_page.refresh_requested.connect(self.reload_all)
        self.dashboard_page.run_mkconfig_requested.connect(self._run_mkconfig_only)
        self.dashboard_page.quick_backup_requested.connect(self._create_manual_backup)

        self.config_page.reload_requested.connect(self.reload_all)
        self.config_page.apply_requested.connect(self._apply_grub_config)

        self.themes_page.activate_theme_requested.connect(self._activate_theme)
        self.themes_page.install_theme_requested.connect(self._install_theme)
        self.themes_page.uninstall_theme_requested.connect(self._uninstall_theme)
        self.themes_page.save_theme_txt_requested.connect(self._save_theme_txt)
        self.themes_page.replace_bg_requested.connect(self._replace_theme_bg)

        self.entries_page.refresh_requested.connect(self.reload_all)
        self.entries_page.set_default_requested.connect(self._set_default_entry)
        self.entries_page.reboot_once_requested.connect(self._reboot_once_entry)
        self.entries_page.save_grub_cfg_requested.connect(self._save_grub_cfg)
        self.entries_page.save_bls_entry_requested.connect(self._save_bls_entry)
        self.entries_page.grubby_set_default_requested.connect(self._grubby_set_default)
        self.entries_page.save_40_custom_requested.connect(self._save_40_custom)

        self.backups_page.create_backup_requested.connect(self._create_manual_backup)
        self.backups_page.restore_backup_requested.connect(self._restore_backup)

        self.settings_page.settings_saved.connect(self._on_settings_saved)

    def navigate_to(self, key: str) -> None:
        page = self._page_map.get(key)
        if not page:
            return
        self.stack.setCurrentWidget(page)
        for k, btn in self._nav_buttons.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def reload_all(self) -> None:
        self.sys_info = detect_system_info(self.settings)
        self.backup_mgr = BackupManager(self.settings.resolved_backup_dir(), self.settings.max_backups)
        self.os_footer.setText(f"{self.sys_info.os_name}\n{self.sys_info.boot_mode}")
        self.dry_badge.setVisible(self.settings.dry_run_mode)

        # Load /etc/default/grub
        if self.sys_info.default_grub_path.exists():
            try:
                self._grub_text = self.sys_info.default_grub_path.read_text(encoding="utf-8", errors="replace")
                self._doc = GrubConfigDocument.parse(self._grub_text)
            except OSError:
                self._grub_text = ""
                self._doc = None
        else:
            self._grub_text = ""
            self._doc = None

        self.dashboard_page.update_data(self.sys_info, self._doc, self.settings.dry_run_mode, self._rice_source)
        self.config_page.load_document(self._grub_text)

        active_theme = self._doc.get_active_value("GRUB_THEME", "") if self._doc else ""
        self.themes_page.set_context(self.sys_info, active_theme)

        # Load grub.cfg entries
        if self.sys_info.grub_cfg_path and self.sys_info.grub_cfg_path.exists():
            try:
                cfg_text = self.sys_info.grub_cfg_path.read_text(encoding="utf-8", errors="replace")
                self.entries_page.set_grub_cfg_text(cfg_text)
            except OSError:
                self.entries_page.set_grub_cfg_text("")
        else:
            self.entries_page.set_grub_cfg_text("")

        # Load BLS entries if present
        bls_list = discover_bls_entries(self.sys_info.bls_entries_dir) if self.sys_info.bls_entries_dir else []
        self.entries_page.set_bls_entries(bls_list, self.sys_info.uses_bls)

        # Load openSUSE custom.cfg or /etc/grub.d/40_custom
        is_suse_cfg = bool(
            self.sys_info.opensuse_custom_cfg
            and self.sys_info.distro_family == "suse"
        )
        custom_target = self.sys_info.opensuse_custom_cfg if is_suse_cfg else self.sys_info.custom_40_path
        if custom_target and custom_target.exists():
            try:
                self.entries_page.set_custom_entries_text(
                    custom_target.read_text(encoding="utf-8", errors="replace"),
                    label_path=str(custom_target),
                    is_suse_cfg=is_suse_cfg,
                )
            except OSError:
                self.entries_page.set_custom_entries_text("", label_path=str(custom_target), is_suse_cfg=is_suse_cfg)
        else:
            self.entries_page.set_custom_entries_text("", label_path=str(custom_target), is_suse_cfg=is_suse_cfg)

        self.backups_page.refresh(self.backup_mgr, self.sys_info.default_grub_path)

    def _auto_backup_if_enabled(self, label: str) -> None:
        if self.settings.auto_backup and not self.settings.dry_run_mode:
            files = [self.sys_info.default_grub_path, self.sys_info.custom_40_path]
            if self.sys_info.grub_cfg_path:
                files.append(self.sys_info.grub_cfg_path)
            self.backup_mgr.create_backup(files, label=label)

    def _apply_grub_config(self, new_text: str, run_mkconfig: bool) -> None:
        if self.settings.confirm_before_apply:
            doc = GrubConfigDocument.parse(new_text)
            diff = doc.unified_diff(self._grub_text)
            dlg = DiffPreviewDialog(diff, self.sys_info.mkconfig_display, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return

        self._auto_backup_if_enabled("Before config apply")
        res = write_file_and_mkconfig(
            self.sys_info.default_grub_path,
            new_text,
            self.sys_info.mkconfig_cmd,
            dry_run=self.settings.dry_run_mode,
            run_mkconfig=run_mkconfig,
        )
        CommandOutputDialog("Apply GRUB Configuration", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _run_mkconfig_only(self) -> None:
        if not self.sys_info.mkconfig_cmd:
            QMessageBox.warning(self, "Command Not Found", "No update-grub or grub-mkconfig command detected.")
            return
        res = run_single_command(self.sys_info.mkconfig_cmd, needs_root=True, dry_run=self.settings.dry_run_mode)
        CommandOutputDialog("Regenerate grub.cfg", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _activate_theme(self, theme_txt_path: str) -> None:
        doc = GrubConfigDocument.parse(self._grub_text)
        if theme_txt_path:
            doc.set_entry("GRUB_THEME", theme_txt_path, enabled=True)
        else:
            if not doc.toggle_entry("GRUB_THEME", False):
                QMessageBox.information(self, "Theme Disabled", "GRUB_THEME is already unset.")
                return
        self._auto_backup_if_enabled("Before theme switch")
        res = write_file_and_mkconfig(
            self.sys_info.default_grub_path,
            doc.to_text(),
            self.sys_info.mkconfig_cmd,
            dry_run=self.settings.dry_run_mode,
            run_mkconfig=True,
        )
        CommandOutputDialog("Switch GRUB Theme", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _install_theme(self, source_dir: Path, theme_name: str) -> None:
        target_dir = self.sys_info.themes_dir or Path("/boot/grub/themes")
        res = install_theme_to_system(source_dir, target_dir, theme_name, dry_run=self.settings.dry_run_mode)
        CommandOutputDialog(f"Install Theme: {theme_name}", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _uninstall_theme(self, theme_dir: Path) -> None:
        res = uninstall_theme_from_system(theme_dir, dry_run=self.settings.dry_run_mode)
        CommandOutputDialog("Uninstall Theme", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _save_theme_txt(self, theme_txt_path: Path, content: str) -> None:
        res = save_theme_txt(theme_txt_path, content, dry_run=self.settings.dry_run_mode)
        CommandOutputDialog("Save theme.txt", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _replace_theme_bg(self, theme_info: GrubThemeInfo, img_path: Path) -> None:
        res = replace_theme_background(theme_info, img_path, dry_run=self.settings.dry_run_mode)
        CommandOutputDialog("Replace Theme Wallpaper", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _set_default_entry(self, index_path: str) -> None:
        if not self.sys_info.grub_set_default_cmd:
            QMessageBox.warning(self, "Unavailable", "grub-set-default was not found on this system.")
            return
        res = run_single_command(
            [self.sys_info.grub_set_default_cmd, index_path],
            needs_root=True,
            dry_run=self.settings.dry_run_mode,
        )
        CommandOutputDialog("Set Default Boot Entry", res, self).exec()

    def _reboot_once_entry(self, index_path: str) -> None:
        if not self.sys_info.grub_reboot_cmd:
            QMessageBox.warning(self, "Unavailable", "grub-reboot was not found on this system.")
            return
        res = run_single_command(
            [self.sys_info.grub_reboot_cmd, index_path],
            needs_root=True,
            dry_run=self.settings.dry_run_mode,
        )
        CommandOutputDialog("Set One-Time Next Boot", res, self).exec()

    def _save_grub_cfg(self, new_cfg: str) -> None:
        if not self.sys_info.grub_cfg_path:
            QMessageBox.warning(self, "Unavailable", "grub.cfg path was not detected.")
            return
        self._auto_backup_if_enabled("Before grub.cfg entry edit")
        res = save_grub_cfg(self.sys_info.grub_cfg_path, new_cfg, dry_run=self.settings.dry_run_mode)
        CommandOutputDialog("Save grub.cfg Edits", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _save_bls_entry(self, entry: BlsEntry) -> None:
        res = save_bls_entry(entry, dry_run=self.settings.dry_run_mode)
        CommandOutputDialog(f"Save BLS Entry: {entry.path.name}", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _grubby_set_default(self, kernel_path: str) -> None:
        if not self.sys_info.grubby_cmd:
            QMessageBox.warning(self, "Unavailable", "grubby was not found on this system.")
            return
        res = run_single_command(
            [self.sys_info.grubby_cmd, "--set-default", kernel_path],
            needs_root=True,
            dry_run=self.settings.dry_run_mode,
        )
        CommandOutputDialog("Set Default Kernel (grubby)", res, self).exec()

    def _save_40_custom(self, content: str, run_mkconfig: bool) -> None:
        is_suse_cfg = bool(
            self.sys_info.opensuse_custom_cfg
            and self.sys_info.distro_family == "suse"
        )
        target = self.sys_info.opensuse_custom_cfg if is_suse_cfg else self.sys_info.custom_40_path
        mode = 0o644 if is_suse_cfg else 0o755
        self._auto_backup_if_enabled("Before custom entry update")
        res = save_40_custom_and_update(
            target,
            content,
            self.sys_info.mkconfig_cmd,
            dry_run=self.settings.dry_run_mode,
            run_mkconfig=run_mkconfig,
            mode=mode,
        )
        CommandOutputDialog("Save Custom Boot Entries", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _create_manual_backup(self) -> None:
        files = [self.sys_info.default_grub_path, self.sys_info.custom_40_path]
        if self.sys_info.grub_cfg_path:
            files.append(self.sys_info.grub_cfg_path)
        rec = self.backup_mgr.create_backup(files, label="Manual backup")
        if rec:
            QMessageBox.information(self, "Backup Created", f"Saved snapshot '{rec.id}'.")
            self.backups_page.refresh(self.backup_mgr, self.sys_info.default_grub_path)
        else:
            QMessageBox.warning(self, "Backup Failed", "No readable GRUB config files found to back up.")

    def _restore_backup(self, content: str) -> None:
        self._auto_backup_if_enabled("Before restore")
        res = write_file_and_mkconfig(
            self.sys_info.default_grub_path,
            content,
            self.sys_info.mkconfig_cmd,
            dry_run=self.settings.dry_run_mode,
            run_mkconfig=True,
        )
        CommandOutputDialog("Restore Backup", res, self).exec()
        if res.ok and not self.settings.dry_run_mode:
            self.reload_all()

    def _on_settings_saved(self, new_settings: AppSettings) -> None:
        self.settings = new_settings
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_app_theme(app, new_settings.ui_theme, new_settings.accent_color)
        self._refresh_rice_label()
        self.reload_all()
