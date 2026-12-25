"""Tests for desktop rice / theme auto-matching (Caelestia, Matugen, Pywal, GTK, KDE)."""

import json

from grub_helper.ui.theme_sync import detect_rice_palette


def test_detect_caelestia(tmp_path):
    scheme = tmp_path / ".local" / "state" / "caelestia" / "scheme.json"
    scheme.parent.mkdir(parents=True)
    scheme.write_text(
        json.dumps(
            {
                "name": "dynamic",
                "mode": "dark",
                "colours": {
                    "background": "0e0e0e",
                    "onBackground": "e5e5e5",
                    "surfaceContainer": "1a1a1a",
                    "surfaceContainerHigh": "202020",
                    "outlineVariant": "474747",
                    "primary": "deaed5",
                    "onPrimary": "404040",
                },
            }
        ),
        encoding="utf-8",
    )
    pal = detect_rice_palette(home=tmp_path)
    assert pal is not None
    assert "Caelestia" in pal.source_name
    assert pal.bg == "#0e0e0e"
    assert pal.accent == "#deaed5"
    assert pal.is_dark is True


def test_detect_pywal(tmp_path):
    wal = tmp_path / ".cache" / "wal" / "colors.json"
    wal.parent.mkdir(parents=True)
    wal.write_text(
        json.dumps(
            {
                "special": {"background": "#101218", "foreground": "#d8dee9"},
                "colors": {"color0": "#101218", "color4": "#88c0d0", "color8": "#4c566a"},
            }
        ),
        encoding="utf-8",
    )
    pal = detect_rice_palette(home=tmp_path)
    assert pal is not None
    assert pal.source_name == "Pywal / Wallust"
    assert pal.accent == "#88c0d0"


def test_detect_gtk_css(tmp_path):
    css = tmp_path / ".config" / "gtk-4.0" / "colors.css"
    css.parent.mkdir(parents=True)
    css.write_text(
        "@define-color window_bg_color #1e1e2e;\n"
        "@define-color window_fg_color #cdd6f4;\n"
        "@define-color accent_bg_color #cba6f7;\n",
        encoding="utf-8",
    )
    pal = detect_rice_palette(home=tmp_path)
    assert pal is not None
    assert "GTK" in pal.source_name
    assert pal.bg == "#1e1e2e"
    assert pal.accent == "#cba6f7"
