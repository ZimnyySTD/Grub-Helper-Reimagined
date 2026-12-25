"""Dashboard page shown on launch with OS, GRUB, and active config summary."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from grub_helper.core.grub_config import GrubConfigDocument
from grub_helper.core.system_info import SystemInfo


class InfoCard(QFrame):
    """Styled card widget for dashboard sections."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(16, 14, 16, 14)
        self._layout.setSpacing(8)

        header = QLabel(title)
        header.setObjectName("SectionTitle")
        self._layout.addWidget(header)

        self._grid = QGridLayout()
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)
        self._layout.addLayout(self._grid)
        self._row = 0

    def add_row(self, key: str, value: str) -> QLabel:
        k_lbl = QLabel(key)
        k_lbl.setObjectName("MutedLabel")
        k_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        v_lbl = QLabel(value)
        v_lbl.setWordWrap(True)
        v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._grid.addWidget(k_lbl, self._row, 0)
        self._grid.addWidget(v_lbl, self._row, 1)
        self._row += 1
        return v_lbl

    def clear_rows(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._row = 0


class DashboardPage(QWidget):
    """System & GRUB overview dashboard."""

    navigate_requested = Signal(str)
    refresh_requested = Signal()
    run_mkconfig_requested = Signal()
    quick_backup_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        # Header
        top_bar = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("System & GRUB Dashboard")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Universal overview of your operating system, GRUB2 installation, and active configuration.")
        subtitle.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        top_bar.addLayout(title_box)
        top_bar.addStretch()

        self.refresh_btn = QPushButton("Refresh Info")
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        top_bar.addWidget(self.refresh_btn)

        self.backup_btn = QPushButton("Quick Backup")
        self.backup_btn.clicked.connect(self.quick_backup_requested.emit)
        top_bar.addWidget(self.backup_btn)

        self.mkconfig_btn = QPushButton("Regenerate grub.cfg")
        self.mkconfig_btn.setObjectName("PrimaryButton")
        self.mkconfig_btn.clicked.connect(self.run_mkconfig_requested.emit)
        top_bar.addWidget(self.mkconfig_btn)

        root.addLayout(top_bar)

        # Scrollable cards area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        grid = QGridLayout(content)
        grid.setSpacing(14)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        self.os_card = InfoCard("Operating System & Firmware")
        self.grub_card = InfoCard("GRUB2 Installation & Paths")
        self.config_card = InfoCard("Active GRUB Configuration")
        self.status_card = InfoCard("Tools & Readiness")

        grid.addWidget(self.os_card, 0, 0)
        grid.addWidget(self.grub_card, 0, 1)
        grid.addWidget(self.config_card, 1, 0)
        grid.addWidget(self.status_card, 1, 1)

        # Quick Actions card
        actions_card = QFrame()
        actions_card.setObjectName("Card")
        actions_layout = QVBoxLayout(actions_card)
        actions_layout.setContentsMargins(16, 14, 16, 14)
        actions_title = QLabel("Quick Actions")
        actions_title.setObjectName("SectionTitle")
        actions_layout.addWidget(actions_title)

        btn_row = QHBoxLayout()
        for label, target in [
            ("Edit GRUB Options (DB & Raw)", "config"),
            ("Manage & Install Themes", "themes"),
            ("Inspect & Edit Boot Entries", "entries"),
            ("View Backups & Rollback", "backups"),
            ("App Settings", "settings"),
        ]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, t=target: self.navigate_requested.emit(t))
            btn_row.addWidget(b)
        actions_layout.addLayout(btn_row)
        grid.addWidget(actions_card, 2, 0, 1, 2)
        grid.setRowStretch(3, 1)

        scroll.setWidget(content)
        root.addWidget(scroll)

    def update_data(
        self,
        info: SystemInfo,
        doc: GrubConfigDocument | None,
        dry_run: bool,
        rice_source: str = "",
    ) -> None:
        self.os_card.clear_rows()
        self.os_card.add_row("Distribution", info.os_name)
        self.os_card.add_row("Family / ID", f"{info.distro_family} ({info.os_id})")
        self.os_card.add_row("Kernel", info.kernel)
        self.os_card.add_row("Architecture", info.arch)
        self.os_card.add_row("Firmware Mode", info.boot_mode)

        self.grub_card.clear_rows()
        self.grub_card.add_row("GRUB Version", info.grub_version)
        self.grub_card.add_row("Flavor / BLS", f"{info.grub_flavor} | BLS: {'Enabled' if info.uses_bls else 'Standard'}")
        self.grub_card.add_row("Config File", str(info.default_grub_path))
        self.grub_card.add_row("GRUB Directory", str(info.grub_dir or "Not detected"))
        self.grub_card.add_row("grub.cfg Path", str(info.grub_cfg_path or "Not detected"))
        self.grub_card.add_row("Themes Directory", str(info.themes_dir or "Not detected"))
        self.grub_card.add_row("Update Command", info.mkconfig_display)

        self.config_card.clear_rows()
        if doc is not None:
            self.config_card.add_row("Default Entry", doc.get_active_value("GRUB_DEFAULT", "(unset)"))
            self.config_card.add_row("Timeout", doc.get_active_value("GRUB_TIMEOUT", "(unset)") + " s")
            self.config_card.add_row("Timeout Style", doc.get_active_value("GRUB_TIMEOUT_STYLE", "(unset)"))
            self.config_card.add_row("Active Theme", doc.get_active_value("GRUB_THEME", "(none)"))
            self.config_card.add_row("OS Prober Disabled", doc.get_active_value("GRUB_DISABLE_OS_PROBER", "(default)"))
            self.config_card.add_row("Kernel Cmdline", doc.get_active_value("GRUB_CMDLINE_LINUX_DEFAULT", "(none)"))
        else:
            self.config_card.add_row("Status", "Could not read /etc/default/grub")

        self.status_card.clear_rows()
        self.status_card.add_row("Privilege Mode", "Root" if info.is_root else ("Unprivileged + pkexec" if info.has_pkexec else "Unprivileged (pkexec missing!)"))
        self.status_card.add_row("Desktop Theme Sync", rice_source or "Manual / Default")
        self.status_card.add_row("OS Prober Binary", "Installed" if info.has_os_prober else "Not installed")
        self.status_card.add_row("Dry-Run Mode", "ON (no system files modified)" if dry_run else "OFF (live changes)")
        if info.warnings:
            self.status_card.add_row("Warnings", "\n".join(f"• {w}" for w in info.warnings))
        else:
            self.status_card.add_row("Health", "All required GRUB paths and tools detected.")
