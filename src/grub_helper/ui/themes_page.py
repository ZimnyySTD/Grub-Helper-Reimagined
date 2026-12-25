"""Universal GRUB2 Theme Manager page."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from grub_helper.core.system_info import SystemInfo
from grub_helper.core.theme_manager import (
    GrubThemeInfo,
    discover_installed_themes,
    find_themes_in_source,
)


class VariantPickerDialog(QDialog):
    """Pick which theme variant(s) to install when an archive contains multiple theme.txt files."""

    def __init__(self, candidates: list[GrubThemeInfo], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Multiple Themes Found in Archive")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select the theme variant you want to install:"))

        self.list_widget = QListWidget()
        for c in candidates:
            item = QListWidgetItem(f"{c.name}  ({c.theme_txt.parent})")
            item.setData(Qt.ItemDataRole.UserRole, c)
            self.list_widget.addItem(item)
        if candidates:
            self.list_widget.setCurrentRow(0)
        layout.addWidget(self.list_widget)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_theme(self) -> GrubThemeInfo | None:
        item = self.list_widget.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None


class ThemesPage(QWidget):
    """Universal GRUB theme browser, archive installer, previewer, and theme.txt editor."""

    activate_theme_requested = Signal(str)  # path to theme.txt (empty string to disable)
    install_theme_requested = Signal(Path, str)  # (source_dir, theme_name)
    uninstall_theme_requested = Signal(Path)  # theme_dir
    save_theme_txt_requested = Signal(Path, str)  # (theme_txt_path, content)
    replace_bg_requested = Signal(object, Path)  # (GrubThemeInfo, image_path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._themes: list[GrubThemeInfo] = []
        self._current_theme: GrubThemeInfo | None = None
        self._temp_dirs: list[Path] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Universal GRUB Theme Manager")
        title.setObjectName("PageTitle")
        sub = QLabel("Install themes from .zip, .tar.gz, .tar.xz, .tar.bz2, or folders; preview, customize, and switch.")
        sub.setObjectName("MutedLabel")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        hdr.addLayout(tbox)
        hdr.addStretch()

        self.install_btn = QPushButton("Install from Archive / Folder...")
        self.install_btn.setObjectName("PrimaryButton")
        self.install_btn.clicked.connect(self._on_install_clicked)
        hdr.addWidget(self.install_btn)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_themes)
        hdr.addWidget(self.refresh_btn)
        root.addLayout(hdr)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left pane: theme list
        left = QFrame()
        left.setObjectName("Card")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.addWidget(QLabel("Installed Themes"))

        self.theme_list = QListWidget()
        self.theme_list.currentRowChanged.connect(self._on_theme_selected)
        left_layout.addWidget(self.theme_list, 1)

        left_btns = QHBoxLayout()
        self.activate_btn = QPushButton("Activate")
        self.activate_btn.setObjectName("PrimaryButton")
        self.activate_btn.clicked.connect(self._on_activate)
        left_btns.addWidget(self.activate_btn)

        self.disable_btn = QPushButton("Disable Theme")
        self.disable_btn.clicked.connect(lambda: self.activate_theme_requested.emit(""))
        left_btns.addWidget(self.disable_btn)

        self.uninstall_btn = QPushButton("Uninstall")
        self.uninstall_btn.setObjectName("DangerButton")
        self.uninstall_btn.clicked.connect(self._on_uninstall)
        left_btns.addWidget(self.uninstall_btn)
        left_layout.addLayout(left_btns)

        splitter.addWidget(left)

        # Right pane: Preview & theme.txt Editor
        right = QTabWidget()

        # Preview tab
        preview_tab = QWidget()
        p_layout = QVBoxLayout(preview_tab)
        p_layout.setContentsMargins(12, 12, 12, 12)
        p_layout.setSpacing(10)

        self.preview_img = QLabel("Select a theme to preview its background and properties.")
        self.preview_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_img.setMinimumHeight(260)
        self.preview_img.setStyleSheet("border: 1px dashed #475569; border-radius: 8px;")
        p_layout.addWidget(self.preview_img, 1)

        self.meta_label = QLabel("")
        self.meta_label.setWordWrap(True)
        self.meta_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        p_layout.addWidget(self.meta_label)

        bg_row = QHBoxLayout()
        self.swap_bg_btn = QPushButton("Replace Background Wallpaper...")
        self.swap_bg_btn.clicked.connect(self._on_swap_bg)
        bg_row.addWidget(self.swap_bg_btn)
        bg_row.addStretch()
        p_layout.addLayout(bg_row)

        right.addTab(preview_tab, "Preview & Info")

        # theme.txt Editor tab
        edit_tab = QWidget()
        e_layout = QVBoxLayout(edit_tab)
        e_layout.setContentsMargins(12, 12, 12, 12)
        self.theme_txt_editor = QPlainTextEdit()
        self.theme_txt_editor.setFont(QFont("Monospace", 10))
        e_layout.addWidget(self.theme_txt_editor, 1)

        save_row = QHBoxLayout()
        save_row.addStretch()
        self.save_txt_btn = QPushButton("Save theme.txt")
        self.save_txt_btn.setObjectName("PrimaryButton")
        self.save_txt_btn.clicked.connect(self._on_save_theme_txt)
        save_row.addWidget(self.save_txt_btn)
        e_layout.addLayout(save_row)

        right.addTab(edit_tab, "Edit theme.txt")

        splitter.addWidget(right)
        splitter.setSizes([320, 600])
        root.addWidget(splitter, 1)

        self._sys_info: SystemInfo | None = None
        self._active_theme_path: str = ""

    def set_context(self, sys_info: SystemInfo, active_theme_path: str) -> None:
        self._sys_info = sys_info
        self._active_theme_path = active_theme_path
        self.refresh_themes()

    def refresh_themes(self) -> None:
        if not self._sys_info:
            return
        dirs: list[Path] = []
        if self._sys_info.themes_dir:
            dirs.append(self._sys_info.themes_dir)
        for cand in (
            Path("/boot/grub/themes"),
            Path("/boot/grub2/themes"),
            Path("/usr/share/grub/themes"),
            Path("/usr/share/grub2/themes"),
        ):
            if cand not in dirs:
                dirs.append(cand)

        self._themes = discover_installed_themes(dirs, active_theme_path=self._active_theme_path)
        self.theme_list.clear()
        for t in self._themes:
            badge = " [ACTIVE]" if t.is_active else ""
            item = QListWidgetItem(f"{t.name}{badge}")
            item.setToolTip(str(t.theme_txt))
            self.theme_list.addItem(item)

        if self._themes:
            self.theme_list.setCurrentRow(0)
        else:
            self._current_theme = None
            self.preview_img.setPixmap(QPixmap())
            self.preview_img.setText("No installed GRUB themes found. Click 'Install from Archive / Folder...' to add one.")
            self.meta_label.clear()
            self.theme_txt_editor.clear()

    def _on_theme_selected(self, row: int) -> None:
        if row < 0 or row >= len(self._themes):
            self._current_theme = None
            return
        t = self._themes[row]
        self._current_theme = t

        if t.background_image and t.background_image.exists():
            pix = QPixmap(str(t.background_image))
            if not pix.isNull():
                scaled = pix.scaled(560, 320, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                self.preview_img.setPixmap(scaled)
            else:
                self.preview_img.setPixmap(QPixmap())
                self.preview_img.setText("Background image could not be decoded.")
        else:
            self.preview_img.setPixmap(QPixmap())
            self.preview_img.setText("No background image specified in theme.txt.")

        props_summary = [
            f"<b>Name:</b> {t.name}",
            f"<b>Path:</b> {t.theme_txt}",
            f"<b>Title Text:</b> {t.properties.get('title-text', '(none)')}",
            f"<b>Desktop Color:</b> {t.properties.get('desktop-color', '(default)')}",
            f"<b>Icons Folder:</b> {'Present' if t.has_icons else 'None'}",
        ]
        self.meta_label.setText("<br>".join(props_summary))

        try:
            self.theme_txt_editor.setPlainText(t.theme_txt.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            self.theme_txt_editor.setPlainText(f"# Could not read {t.theme_txt}: {exc}")

    def _on_install_clicked(self) -> None:
        msg = QMessageBox(self)
        msg.setWindowTitle("Install GRUB Theme")
        msg.setText("Choose how you want to import the theme:")
        archive_btn = msg.addButton("From Archive (.zip, .tar.gz, .tar.xz...)", QMessageBox.ButtonRole.AcceptRole)
        folder_btn = msg.addButton("From Folder", QMessageBox.ButtonRole.ActionRole)
        msg.addButton(QMessageBox.StandardButton.Cancel)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == archive_btn:
            path_str, _ = QFileDialog.getOpenFileName(
                self,
                "Select GRUB Theme Archive",
                str(Path.home()),
                "Archives (*.zip *.tar.gz *.tgz *.tar.xz *.txz *.tar.bz2 *.tbz2 *.tar);;All Files (*)",
            )
        elif clicked == folder_btn:
            path_str = QFileDialog.getExistingDirectory(self, "Select GRUB Theme Folder", str(Path.home()))
        else:
            return

        if not path_str:
            return

        try:
            candidates, temp_dir = find_themes_in_source(Path(path_str))
        except Exception as exc:
            QMessageBox.critical(self, "Extraction Error", f"Failed to inspect theme source:\n{exc}")
            return

        if not candidates:
            if temp_dir:
                shutil.rmtree(temp_dir, ignore_errors=True)
            QMessageBox.warning(self, "No Theme Found", "No theme.txt file was found inside the selected archive or folder.")
            return

        chosen = candidates[0]
        if len(candidates) > 1:
            dlg = VariantPickerDialog(candidates, self)
            if dlg.exec() != QDialog.DialogCode.Accepted or dlg.selected_theme() is None:
                if temp_dir:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                return
            chosen = dlg.selected_theme()  # type: ignore[assignment]

        self.install_theme_requested.emit(chosen.directory, chosen.name)
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _on_activate(self) -> None:
        if not self._current_theme:
            return
        self.activate_theme_requested.emit(str(self._current_theme.theme_txt))

    def _on_uninstall(self) -> None:
        if not self._current_theme:
            return
        reply = QMessageBox.question(
            self,
            "Uninstall Theme",
            f"Remove theme '{self._current_theme.name}' from {self._current_theme.directory}?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.uninstall_theme_requested.emit(self._current_theme.directory)

    def _on_save_theme_txt(self) -> None:
        if not self._current_theme:
            return
        self.save_theme_txt_requested.emit(self._current_theme.theme_txt, self.theme_txt_editor.toPlainText())

    def _on_swap_bg(self) -> None:
        if not self._current_theme:
            return
        img_str, _ = QFileDialog.getOpenFileName(
            self,
            "Select Background Image",
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.tga);;All Files (*)",
        )
        if img_str:
            self.replace_bg_requested.emit(self._current_theme, Path(img_str))
