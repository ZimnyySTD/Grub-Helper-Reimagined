"""Entry point for Grub Helper."""

from __future__ import annotations

import sys


def main() -> int:
    """Launch the Grub Helper GUI application."""
    from PySide6.QtWidgets import QApplication
    from grub_helper.app_settings import AppSettings
    from grub_helper.ui.main_window import MainWindow
    from grub_helper.ui.styles import apply_app_theme

    app = QApplication(sys.argv)
    app.setApplicationName("Grub Helper Reimagined")
    app.setOrganizationName("GrubHelper")

    settings = AppSettings.load()
    apply_app_theme(app, settings.ui_theme, settings.accent_color)

    window = MainWindow(settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
