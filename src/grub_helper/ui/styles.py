"""Application QSS theming (Auto/Rice, Dark, Light, System) with live palette support."""

from __future__ import annotations

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from grub_helper.ui.theme_sync import RicePalette, detect_rice_palette


def _build_qss_from_colors(
    bg: str,
    surface: str,
    surface_alt: str,
    border: str,
    text: str,
    muted: str,
    sidebar_bg: str,
    input_bg: str,
    accent: str,
    accent_text: str = "#ffffff",
    danger: str = "#991b1b",
) -> str:
    return f"""
    QMainWindow, QWidget {{
        background-color: {bg};
        color: {text};
        font-family: "Inter", "Noto Sans", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QFrame#Sidebar {{
        background-color: {sidebar_bg};
        border-right: 1px solid {border};
    }}
    QPushButton#NavButton {{
        background-color: transparent;
        border: none;
        border-radius: 8px;
        padding: 10px 14px;
        text-align: left;
        font-weight: 500;
        color: {muted};
    }}
    QPushButton#NavButton:hover {{
        background-color: {surface_alt};
        color: {text};
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: {accent};
        color: {accent_text};
        font-weight: 600;
    }}
    QFrame#Card {{
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 10px;
    }}
    QLabel#PageTitle {{
        font-size: 20px;
        font-weight: 700;
        color: {text};
    }}
    QLabel#SectionTitle {{
        font-size: 14px;
        font-weight: 600;
        color: {text};
    }}
    QLabel#MutedLabel {{
        color: {muted};
        font-size: 12px;
    }}
    QLabel#BadgeOk {{
        background-color: #166534;
        color: #dcfce7;
        border-radius: 6px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#BadgeWarn {{
        background-color: #854d0e;
        color: #fef9c3;
        border-radius: 6px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton {{
        background-color: {surface_alt};
        border: 1px solid {border};
        border-radius: 6px;
        padding: 7px 14px;
        color: {text};
        font-weight: 500;
    }}
    QPushButton:hover {{
        border-color: {accent};
    }}
    QPushButton#PrimaryButton {{
        background-color: {accent};
        border: 1px solid {accent};
        color: {accent_text};
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        opacity: 0.9;
    }}
    QPushButton#DangerButton {{
        background-color: {danger};
        border: 1px solid {danger};
        color: #ffffff;
        font-weight: 600;
    }}
    QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox {{
        background-color: {input_bg};
        border: 1px solid {border};
        border-radius: 6px;
        padding: 6px 8px;
        color: {text};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border-color: {accent};
    }}
    QTableWidget, QListWidget, QTreeWidget {{
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 8px;
        gridline-color: {border};
        alternate-background-color: {surface_alt};
    }}
    QHeaderView::section {{
        background-color: {surface_alt};
        color: {text};
        padding: 6px 8px;
        border: none;
        border-bottom: 1px solid {border};
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {border};
        border-radius: 8px;
        background-color: {surface};
    }}
    QTabBar::tab {{
        background-color: {surface_alt};
        color: {muted};
        padding: 8px 16px;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        margin-right: 4px;
    }}
    QTabBar::tab:selected {{
        background-color: {surface};
        color: {text};
        font-weight: 600;
        border-bottom: 2px solid {accent};
    }}
    """


def apply_app_theme(app: QApplication, theme_mode: str, accent_color: str) -> RicePalette | None:
    """Apply Auto (Rice/DE), Dark, Light, or System theme to the QApplication.

    Returns the detected RicePalette if 'auto' matched a rice/DE theme.
    """
    mode = theme_mode.lower().strip()
    if mode == "auto":
        pal = detect_rice_palette()
        if pal is not None:
            app.setStyleSheet(
                _build_qss_from_colors(
                    bg=pal.bg,
                    surface=pal.surface,
                    surface_alt=pal.surface_alt,
                    border=pal.border,
                    text=pal.text,
                    muted=pal.muted,
                    sidebar_bg=pal.sidebar_bg,
                    input_bg=pal.input_bg,
                    accent=pal.accent,
                    accent_text=pal.accent_text,
                    danger=pal.danger,
                )
            )
            return pal
        mode = "system"

    if mode == "system":
        palette = app.palette()
        bg_lightness = palette.color(QPalette.ColorRole.Window).lightness()
        is_dark = bg_lightness < 128
    elif mode == "light":
        is_dark = False
    else:
        is_dark = True

    accent = accent_color or "#3b82f6"
    if is_dark:
        qss = _build_qss_from_colors(
            bg="#12151c",
            surface="#1a1f29",
            surface_alt="#222836",
            border="#2e3648",
            text="#e6ebf5",
            muted="#94a3b8",
            sidebar_bg="#0e1117",
            input_bg="#141821",
            accent=accent,
        )
    else:
        qss = _build_qss_from_colors(
            bg="#f4f6fa",
            surface="#ffffff",
            surface_alt="#eef2f7",
            border="#d5dce6",
            text="#18202c",
            muted="#5b677a",
            sidebar_bg="#e9eef5",
            input_bg="#ffffff",
            accent=accent,
        )
    app.setStyleSheet(qss)
    return None
