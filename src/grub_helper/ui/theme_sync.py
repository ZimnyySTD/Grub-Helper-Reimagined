"""Auto-detect and match desktop rice / system color schemes (Caelestia, Matugen, Pywal, Qt6ct, GTK, KDE)."""

from __future__ import annotations

import configparser
import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class RicePalette:
    """Normalized color palette extracted from a desktop rice or system theme."""

    source_name: str  # e.g. "Caelestia Dots", "Pywal", "Matugen", "Qt6ct", "GTK", "KDE Plasma"
    source_path: Path
    is_dark: bool
    bg: str
    surface: str
    surface_alt: str
    border: str
    text: str
    muted: str
    sidebar_bg: str
    input_bg: str
    accent: str
    accent_text: str = "#ffffff"
    danger: str = "#d78890"
    warning_bg: str = "#854d0e"
    warning_fg: str = "#fef9c3"


def _norm_hex(color: str, fallback: str = "#3b82f6") -> str:
    c = color.strip()
    if not c:
        return fallback
    if not c.startswith("#"):
        c = "#" + c
    if re.fullmatch(r"#[0-9a-fA-F]{6}", c):
        return c.lower()
    if re.fullmatch(r"#[0-9a-fA-F]{8}", c):
        return c[:7].lower()
    return fallback


def _is_dark_hex(hex_color: str) -> bool:
    c = _norm_hex(hex_color, "#12151c").lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return luminance < 128


def _from_caelestia(path: Path) -> RicePalette | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        colours = data.get("colours", {})
        if not colours:
            return None
        bg = _norm_hex(colours.get("background") or colours.get("base", "0e0e0e"))
        is_dark = data.get("mode", "dark") == "dark" if "mode" in data else _is_dark_hex(bg)
        return RicePalette(
            source_name=f"Caelestia ({data.get('name', 'dynamic')})",
            source_path=path,
            is_dark=is_dark,
            bg=bg,
            surface=_norm_hex(colours.get("surfaceContainer") or colours.get("surface0", "1a1a1a")),
            surface_alt=_norm_hex(colours.get("surfaceContainerHigh") or colours.get("surface1", "202020")),
            border=_norm_hex(colours.get("outlineVariant") or colours.get("surface2", "474747")),
            text=_norm_hex(colours.get("onBackground") or colours.get("text", "e5e5e5")),
            muted=_norm_hex(colours.get("onSurfaceVariant") or colours.get("subtext1", "ababab")),
            sidebar_bg=_norm_hex(colours.get("mantle") or colours.get("surfaceContainerLow", "131313")),
            input_bg=_norm_hex(colours.get("surfaceContainerLowest") or colours.get("crust", "0d0d0d")),
            accent=_norm_hex(colours.get("primary") or colours.get("mauve", "c6c6c6")),
            accent_text=_norm_hex(colours.get("onPrimary", "ffffff")),
            danger=_norm_hex(colours.get("error", "d78890")),
        )
    except Exception:
        return None


def _from_pywal(path: Path) -> RicePalette | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        special = data.get("special", {})
        colors = data.get("colors", {})
        bg = _norm_hex(special.get("background") or colors.get("color0", "#12151c"))
        fg = _norm_hex(special.get("foreground") or colors.get("color7", "#e6ebf5"))
        accent = _norm_hex(colors.get("color4") or colors.get("color1", "#3b82f6"))
        surface = _norm_hex(colors.get("color0", bg))
        muted = _norm_hex(colors.get("color8", "#94a3b8"))
        is_dark = _is_dark_hex(bg)
        return RicePalette(
            source_name="Pywal / Wallust",
            source_path=path,
            is_dark=is_dark,
            bg=bg,
            surface=surface,
            surface_alt=_norm_hex(colors.get("color8", "#222836")),
            border=muted,
            text=fg,
            muted=muted,
            sidebar_bg=bg,
            input_bg=bg,
            accent=accent,
            accent_text="#ffffff" if _is_dark_hex(accent) else "#111111",
        )
    except Exception:
        return None


def _from_matugen(path: Path) -> RicePalette | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        colors = data.get("colors", data)
        dark = colors.get("dark", colors)
        if not isinstance(dark, dict) or "background" not in dark:
            return None

        def pick(k: str, fb: str) -> str:
            val = dark.get(k, fb)
            if isinstance(val, dict):
                val = val.get("color", fb)
            return _norm_hex(str(val), fb)

        bg = pick("background", "#12151c")
        accent = pick("primary", "#3b82f6")
        return RicePalette(
            source_name="Matugen",
            source_path=path,
            is_dark=_is_dark_hex(bg),
            bg=bg,
            surface=pick("surface_container", "#1a1f29"),
            surface_alt=pick("surface_container_high", "#222836"),
            border=pick("outline_variant", "#2e3648"),
            text=pick("on_background", "#e6ebf5"),
            muted=pick("on_surface_variant", "#94a3b8"),
            sidebar_bg=pick("surface_container_low", bg),
            input_bg=pick("surface_container_lowest", bg),
            accent=accent,
            accent_text=pick("on_primary", "#ffffff"),
        )
    except Exception:
        return None


def _from_gtk_css(path: Path) -> RicePalette | None:
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        defs: dict[str, str] = {}
        for m in re.finditer(r"@define-color\s+([A-Za-z0-9_-]+)\s+(#[0-9a-fA-F]{6,8})\s*;", text):
            defs[m.group(1)] = _norm_hex(m.group(2))
        if "window_bg_color" not in defs and "theme_bg_color" not in defs:
            return None
        bg = defs.get("window_bg_color") or defs.get("theme_bg_color", "#12151c")
        fg = defs.get("window_fg_color") or defs.get("theme_fg_color", "#e6ebf5")
        accent = defs.get("accent_bg_color") or defs.get("accent_color") or defs.get("theme_selected_bg_color", "#3b82f6")
        surface = defs.get("view_bg_color") or defs.get("card_bg_color") or bg
        sidebar = defs.get("sidebar_bg_color") or defs.get("headerbar_bg_color") or bg
        return RicePalette(
            source_name=f"GTK ({path.parent.name})",
            source_path=path,
            is_dark=_is_dark_hex(bg),
            bg=bg,
            surface=surface,
            surface_alt=defs.get("headerbar_bg_color", surface),
            border=defs.get("borders", "#2e3648"),
            text=fg,
            muted=defs.get("insensitive_fg_color", "#94a3b8"),
            sidebar_bg=sidebar,
            input_bg=defs.get("view_bg_color", bg),
            accent=accent,
            accent_text=defs.get("accent_fg_color", "#ffffff"),
        )
    except Exception:
        return None


def _from_kdeglobals(path: Path) -> RicePalette | None:
    if not path.is_file():
        return None
    try:
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(path, encoding="utf-8")
        if not cp.has_section("Colors:Window"):
            return None

        def rgb_to_hex(section: str, key: str, fb: str) -> str:
            raw = cp.get(section, key, fallback="")
            parts = [p.strip() for p in raw.split(",")]
            if len(parts) >= 3:
                try:
                    r, g, b = int(parts[0]), int(parts[1]), int(parts[2])
                    return f"#{r:02x}{g:02x}{b:02x}"
                except ValueError:
                    pass
            return fb

        bg = rgb_to_hex("Colors:Window", "BackgroundNormal", "#12151c")
        fg = rgb_to_hex("Colors:Window", "ForegroundNormal", "#e6ebf5")
        surface = rgb_to_hex("Colors:View", "BackgroundNormal", bg)
        accent = rgb_to_hex("Colors:Selection", "BackgroundNormal", "#3b82f6")
        return RicePalette(
            source_name="KDE Plasma (kdeglobals)",
            source_path=path,
            is_dark=_is_dark_hex(bg),
            bg=bg,
            surface=surface,
            surface_alt=rgb_to_hex("Colors:Window", "BackgroundAlternate", surface),
            border=rgb_to_hex("Colors:Window", "ForegroundInactive", "#2e3648"),
            text=fg,
            muted=rgb_to_hex("Colors:Window", "ForegroundInactive", "#94a3b8"),
            sidebar_bg=bg,
            input_bg=surface,
            accent=accent,
            accent_text=rgb_to_hex("Colors:Selection", "ForegroundNormal", "#ffffff"),
        )
    except Exception:
        return None


def detect_rice_palette(home: Path | None = None) -> RicePalette | None:
    """Probe common rice & desktop color files in priority order."""
    h = home or Path.home()

    # 1. Caelestia Dots
    for p in (
        h / ".local" / "state" / "caelestia" / "scheme.json",
        h / ".config" / "caelestia" / "scheme.json",
    ):
        pal = _from_caelestia(p)
        if pal:
            return pal

    # 2. Matugen
    for p in (
        h / ".config" / "matugen" / "colors.json",
        h / ".cache" / "matugen" / "colors.json",
    ):
        pal = _from_matugen(p)
        if pal:
            return pal

    # 3. Pywal / Wallust
    for p in (
        h / ".cache" / "wal" / "colors.json",
        h / ".cache" / "wallust" / "colors.json",
    ):
        pal = _from_pywal(p)
        if pal:
            return pal

    # 4. GTK 4 / GTK 3 CSS
    for p in (
        h / ".config" / "gtk-4.0" / "colors.css",
        h / ".config" / "gtk-4.0" / "gtk.css",
        h / ".config" / "gtk-3.0" / "colors.css",
        h / ".config" / "gtk-3.0" / "gtk.css",
    ):
        pal = _from_gtk_css(p)
        if pal:
            return pal

    # 5. KDE Plasma
    pal = _from_kdeglobals(h / ".config" / "kdeglobals")
    if pal:
        return pal

    return None


def watchable_theme_paths(home: Path | None = None) -> list[str]:
    """Return existing theme files/dirs that can be watched for live rice updates."""
    h = home or Path.home()
    candidates = [
        h / ".local" / "state" / "caelestia" / "scheme.json",
        h / ".config" / "caelestia" / "scheme.json",
        h / ".config" / "matugen" / "colors.json",
        h / ".cache" / "wal" / "colors.json",
        h / ".config" / "gtk-4.0" / "colors.css",
        h / ".config" / "gtk-3.0" / "colors.css",
        h / ".config" / "kdeglobals",
    ]
    return [str(p) for p in candidates if p.exists()]
