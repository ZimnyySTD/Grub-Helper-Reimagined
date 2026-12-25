"""Structured database-style parser & serializer for /etc/default/grub."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class GrubOptionSpec:
    """Metadata for a well-known GRUB2 /etc/default/grub option."""

    key: str
    category: str
    value_type: str  # "str", "int", "bool", "enum", "path", "kernel_args"
    description: str
    default_hint: str = ""
    choices: tuple[str, ...] = ()


GRUB_OPTION_CATALOG: dict[str, GrubOptionSpec] = {
    spec.key: spec
    for spec in [
        GrubOptionSpec(
            "GRUB_DEFAULT",
            "Boot & Timeout",
            "str",
            "Default menu entry (0, saved, or exact menuentry title/id).",
            "0",
            ("0", "saved"),
        ),
        GrubOptionSpec(
            "GRUB_SAVEDEFAULT",
            "Boot & Timeout",
            "bool",
            "Remember the last selected boot entry as the new default (requires GRUB_DEFAULT=saved).",
            "true",
            ("true", "false"),
        ),
        GrubOptionSpec(
            "GRUB_TIMEOUT",
            "Boot & Timeout",
            "int",
            "Seconds to wait before booting the default entry (-1 waits indefinitely).",
            "5",
        ),
        GrubOptionSpec(
            "GRUB_TIMEOUT_STYLE",
            "Boot & Timeout",
            "enum",
            "Menu display behavior during timeout: menu (visible), countdown, or hidden.",
            "menu",
            ("menu", "countdown", "hidden"),
        ),
        GrubOptionSpec(
            "GRUB_RECORDFAIL_TIMEOUT",
            "Boot & Timeout",
            "int",
            "Timeout in seconds if the previous boot failed.",
            "5",
        ),
        GrubOptionSpec(
            "GRUB_DISTRIBUTOR",
            "Boot & Timeout",
            "str",
            "Distributor name shown in generated boot menu entries.",
            "$(sed 's, release .*$,,g' /etc/system-release)",
        ),
        GrubOptionSpec(
            "GRUB_CMDLINE_LINUX_DEFAULT",
            "Kernel Parameters",
            "kernel_args",
            "Kernel arguments appended only to normal (non-recovery) boot entries.",
            "quiet splash",
        ),
        GrubOptionSpec(
            "GRUB_CMDLINE_LINUX",
            "Kernel Parameters",
            "kernel_args",
            "Kernel arguments appended to all Linux boot entries (including recovery).",
            "",
        ),
        GrubOptionSpec(
            "GRUB_THEME",
            "Appearance & Display",
            "path",
            "Path to the active GRUB theme's theme.txt file.",
            "/boot/grub/themes/my-theme/theme.txt",
        ),
        GrubOptionSpec(
            "GRUB_BACKGROUND",
            "Appearance & Display",
            "path",
            "Path to a standalone background image (used when no theme overrides it).",
            "",
        ),
        GrubOptionSpec(
            "GRUB_GFXMODE",
            "Appearance & Display",
            "enum",
            "Graphical resolution of the GRUB menu (e.g. 1920x1080, auto).",
            "auto",
            ("auto", "1920x1080", "2560x1440", "3840x2160", "1280x720", "1024x768"),
        ),
        GrubOptionSpec(
            "GRUB_GFXPAYLOAD_LINUX",
            "Appearance & Display",
            "enum",
            "Set to 'keep' to preserve GRUB_GFXMODE resolution into Linux kernel boot.",
            "keep",
            ("keep", "text"),
        ),
        GrubOptionSpec(
            "GRUB_TERMINAL_OUTPUT",
            "Appearance & Display",
            "enum",
            "Output terminal: gfxterm (graphical) or console (text-only).",
            "gfxterm",
            ("gfxterm", "console", "serial"),
        ),
        GrubOptionSpec(
            "GRUB_TERMINAL_INPUT",
            "Appearance & Display",
            "enum",
            "Input terminal device.",
            "console",
            ("console", "serial", "at_keyboard"),
        ),
        GrubOptionSpec(
            "GRUB_COLOR_NORMAL",
            "Appearance & Display",
            "str",
            "Foreground/background color pair for normal text (when no theme is active).",
            "light-gray/black",
        ),
        GrubOptionSpec(
            "GRUB_COLOR_HIGHLIGHT",
            "Appearance & Display",
            "str",
            "Foreground/background color pair for selected item.",
            "white/blue",
        ),
        GrubOptionSpec(
            "GRUB_DISABLE_OS_PROBER",
            "Detection & Advanced",
            "bool",
            "Disable scanning other partitions for Windows/macOS/Linux (false = enable OS Prober).",
            "false",
            ("false", "true"),
        ),
        GrubOptionSpec(
            "GRUB_DISABLE_RECOVERY",
            "Detection & Advanced",
            "bool",
            "Hide automatically generated recovery/fallback menu entries.",
            "true",
            ("true", "false"),
        ),
        GrubOptionSpec(
            "GRUB_DISABLE_SUBMENU",
            "Detection & Advanced",
            "bool",
            "Flatten advanced options into the top-level menu instead of a submenu.",
            "y",
            ("y", "n"),
        ),
        GrubOptionSpec(
            "GRUB_ENABLE_CRYPTODISK",
            "Detection & Advanced",
            "bool",
            "Enable LUKS / encrypted /boot support in GRUB.",
            "y",
            ("y", "n"),
        ),
        GrubOptionSpec(
            "GRUB_ENABLE_BLSCORE",
            "Detection & Advanced",
            "bool",
            "Use Boot Loader Specification (/boot/loader/entries/*.conf) on Fedora/RHEL.",
            "true",
            ("true", "false"),
        ),
        GrubOptionSpec(
            "GRUB_INIT_TUNE",
            "Detection & Advanced",
            "str",
            "PC speaker beep tune played when GRUB starts (tempo freq dur ...).",
            "480 440 1",
        ),
    ]
}

_LINE_RE = re.compile(
    r"^(?P<indent>\s*)(?P<comment>#\s*)?(?P<key>[A-Za-z_][A-Za-z0-9_]*)=(?P<raw_val>.*)$"
)


def _unquote(raw: str) -> tuple[str, str]:
    """Return (value, quote_char) from a shell-style assignment RHS."""
    stripped = raw.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ('"', "'"):
        return stripped[1:-1], stripped[0]
    return stripped, ""


def _format_assignment(key: str, value: str, enabled: bool, quote: str = '"') -> str:
    """Format a GRUB key=value line."""
    # Use quotes if value has spaces, special chars, is empty, or previously had quotes
    needs_quotes = (
        quote in ('"', "'")
        or value == ""
        or any(ch in value for ch in (" ", "\t", "#", "$", ";", "&", "|", "(", ")"))
    )
    if needs_quotes:
        q = quote if quote in ('"', "'") else '"'
        rhs = f"{q}{value}{q}"
    else:
        rhs = value
    prefix = "" if enabled else "#"
    return f"{prefix}{key}={rhs}"


@dataclass
class GrubEntry:
    """One structured configuration option in /etc/default/grub."""

    key: str
    value: str
    enabled: bool = True
    quote: str = '"'
    inline_comment: str = ""
    line_index: int | None = None

    @property
    def spec(self) -> GrubOptionSpec | None:
        return GRUB_OPTION_CATALOG.get(self.key)


@dataclass
class GrubConfigDocument:
    """Round-trip structured representation of /etc/default/grub."""

    raw_lines: list[str] = field(default_factory=list)
    entries: list[GrubEntry] = field(default_factory=list)

    @classmethod
    def parse(cls, text: str) -> "GrubConfigDocument":
        lines = text.splitlines()
        entries: list[GrubEntry] = []
        seen_keys: set[str] = set()

        for idx, line in enumerate(lines):
            match = _LINE_RE.match(line)
            if not match:
                continue
            is_commented = match.group("comment") is not None
            key = match.group("key")
            raw_val = match.group("raw_val").strip()

            # Heuristic: ignore prose comments like "# If you change this file..."
            # Only treat commented lines as GRUB options if key is uppercase or known
            if is_commented and not (key.isupper() and (key.startswith("GRUB_") or key in GRUB_OPTION_CATALOG)):
                continue

            val, quote = _unquote(raw_val)
            # If key already seen, prefer active or latest
            if key in seen_keys:
                existing = next((e for e in entries if e.key == key), None)
                if existing and not existing.enabled and not is_commented:
                    entries.remove(existing)
                else:
                    continue

            seen_keys.add(key)
            entries.append(
                GrubEntry(
                    key=key,
                    value=val,
                    enabled=not is_commented,
                    quote=quote,
                    line_index=idx,
                )
            )

        return cls(raw_lines=lines, entries=entries)

    def get(self, key: str) -> GrubEntry | None:
        for entry in self.entries:
            if entry.key == key:
                return entry
        return None

    def get_active_value(self, key: str, default: str = "") -> str:
        entry = self.get(key)
        if entry and entry.enabled:
            return entry.value
        return default

    def set_entry(self, key: str, value: str, enabled: bool = True) -> GrubEntry:
        existing = self.get(key)
        if existing is not None:
            existing.value = value
            existing.enabled = enabled
            return existing
        entry = GrubEntry(key=key, value=value, enabled=enabled, line_index=None)
        self.entries.append(entry)
        return entry

    def toggle_entry(self, key: str, enabled: bool) -> bool:
        existing = self.get(key)
        if existing is None:
            return False
        existing.enabled = enabled
        return True

    def remove_entry(self, key: str) -> bool:
        existing = self.get(key)
        if existing is None:
            return False
        if existing.line_index is not None and 0 <= existing.line_index < len(self.raw_lines):
            self.raw_lines[existing.line_index] = ""
        self.entries.remove(existing)
        return True

    def to_text(self) -> str:
        lines = list(self.raw_lines)
        appended: list[str] = []

        for entry in self.entries:
            formatted = _format_assignment(entry.key, entry.value, entry.enabled, entry.quote)
            if entry.line_index is not None and 0 <= entry.line_index < len(lines):
                lines[entry.line_index] = formatted
            else:
                appended.append(formatted)

        # Clean up trailing empty lines before appending new keys
        result = "\n".join(lines).rstrip("\n")
        if appended:
            if result:
                result += "\n\n"
            result += "\n".join(appended)
        if result and not result.endswith("\n"):
            result += "\n"
        return result

    def unified_diff(self, original_text: str, fromfile: str = "/etc/default/grub (current)", tofile: str = "/etc/default/grub (pending)") -> str:
        new_text = self.to_text()
        diff_lines = difflib.unified_diff(
            original_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=fromfile,
            tofile=tofile,
        )
        return "".join(diff_lines)
