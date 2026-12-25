"""GRUB2 boot entry inspector, BLS editor, grub.cfg entry editor, and 40_custom/custom.cfg manager."""

from __future__ import annotations

import os
import re
import shlex
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from grub_helper.core.privilege import CommandResult, run_privileged_script


@dataclass
class BootEntry:
    """A parsed menuentry from grub.cfg."""

    index_path: str  # e.g. "0", "1", "2>0"
    title: str
    classes: list[str] = field(default_factory=list)
    submenu: str = ""
    source_hint: str = ""  # e.g. "Linux", "Recovery", "Windows", "Firmware", "Diagnostic"
    kernel_line: str = ""
    raw_block: str = ""
    start_line: int = -1
    end_line: int = -1


@dataclass
class BlsEntry:
    """Boot Loader Specification entry (/boot/loader/entries/*.conf)."""

    path: Path
    title: str = ""
    version: str = ""
    linux: str = ""
    initrd: str = ""
    options: str = ""
    extra_lines: list[str] = field(default_factory=list)


@dataclass
class CustomMenuEntry:
    """A custom menuentry block stored in /etc/grub.d/40_custom or /boot/grub2/custom.cfg."""

    title: str
    body: str


_MENUENTRY_RE = re.compile(
    r"""^\s*menuentry\s+(?P<q>['"])(?P<title>.*?)(?P=q)(?P<rest>.*?)\{\s*$"""
)
_SUBMENU_RE = re.compile(
    r"""^\s*submenu\s+(?P<q>['"])(?P<title>.*?)(?P=q)(?P<rest>.*?)\{\s*$"""
)
_CLASS_RE = re.compile(r"--class\s+([A-Za-z0-9._-]+)")
_LINUX_LINE_RE = re.compile(r"^(\s*(?:linux|linuxefi|linux16)\s+\S+)(.*)$")


def _classify_title(title: str) -> str:
    lower = title.lower()
    if "recovery" in lower or "fallback" in lower or "rescue" in lower:
        return "Recovery"
    if "windows" in lower:
        return "Windows"
    if "uefi" in lower or "firmware" in lower:
        return "Firmware"
    if "memtest" in lower:
        return "Diagnostic"
    return "Linux"


def parse_grub_cfg_entries(cfg_text: str) -> list[BootEntry]:
    """Parse top-level and submenu entries from grub.cfg text with line spans and kernel lines."""
    lines = cfg_text.splitlines()
    entries: list[BootEntry] = []
    top_index = 0
    sub_stack: list[tuple[str, int, int]] = []
    brace_depth = 0

    i = 0
    while i < len(lines):
        raw_line = lines[i]
        line = raw_line.strip()
        if not line or line.startswith("#"):
            i += 1
            continue

        sub_match = _SUBMENU_RE.match(raw_line)
        if sub_match:
            sub_title = sub_match.group("title")
            sub_stack.append((sub_title, brace_depth, 0))
            brace_depth += line.count("{") - line.count("}")
            if len(sub_stack) == 1:
                top_index += 1
            i += 1
            continue

        entry_match = _MENUENTRY_RE.match(raw_line)
        if entry_match:
            title = entry_match.group("title")
            rest = entry_match.group("rest")
            classes = _CLASS_RE.findall(rest)

            if sub_stack:
                parent_title, parent_depth, child_idx = sub_stack[-1]
                parent_top = top_index - 1
                idx_path = f"{parent_top}>{child_idx}"
                sub_stack[-1] = (parent_title, parent_depth, child_idx + 1)
                submenu_name = parent_title
            else:
                idx_path = str(top_index)
                top_index += 1
                submenu_name = ""

            start_idx = i
            entry_depth = line.count("{") - line.count("}")
            block_lines = [raw_line]
            kernel_line = ""
            j = i + 1
            while j < len(lines) and entry_depth > 0:
                bl = lines[j]
                block_lines.append(bl)
                if not kernel_line and _LINUX_LINE_RE.match(bl):
                    kernel_line = bl.strip()
                entry_depth += bl.count("{") - bl.count("}")
                j += 1

            entries.append(
                BootEntry(
                    index_path=idx_path,
                    title=title,
                    classes=classes,
                    submenu=submenu_name,
                    source_hint=_classify_title(title),
                    kernel_line=kernel_line,
                    raw_block="\n".join(block_lines),
                    start_line=start_idx,
                    end_line=j - 1,
                )
            )
            i = j
            continue

        brace_depth += line.count("{") - line.count("}")
        while sub_stack and brace_depth <= sub_stack[-1][1]:
            sub_stack.pop()
        i += 1

    return entries


def rename_grub_cfg_entry(cfg_text: str, entry: BootEntry, new_title: str) -> str:
    """Rename a specific menuentry in grub.cfg text."""
    if entry.start_line < 0:
        return cfg_text
    lines = cfg_text.splitlines(keepends=True)
    if entry.start_line >= len(lines):
        return cfg_text
    safe_title = new_title.replace("'", "'\\''")
    lines[entry.start_line] = re.sub(
        r"""(^\s*menuentry\s+)(['"]).*?\2""",
        rf"\1'{safe_title}'",
        lines[entry.start_line],
        count=1,
    )
    return "".join(lines)


def update_grub_cfg_entry_kernel_args(cfg_text: str, entry: BootEntry, new_args: str) -> str:
    """Replace kernel arguments on the linux/linuxefi line of a menuentry in grub.cfg."""
    if entry.start_line < 0 or entry.end_line < entry.start_line:
        return cfg_text
    lines = cfg_text.splitlines(keepends=True)
    for idx in range(entry.start_line, min(entry.end_line + 1, len(lines))):
        line = lines[idx]
        nl = "\n" if line.endswith("\n") else ""
        m = _LINUX_LINE_RE.match(line.rstrip("\r\n"))
        if m:
            prefix = m.group(1)
            suffix = f" {new_args.strip()}" if new_args.strip() else ""
            lines[idx] = f"{prefix}{suffix}{nl}"
            break
    return "".join(lines)


def remove_grub_cfg_entry(cfg_text: str, entry: BootEntry) -> str:
    """Remove a menuentry block from grub.cfg text."""
    if entry.start_line < 0 or entry.end_line < entry.start_line:
        return cfg_text
    lines = cfg_text.splitlines(keepends=True)
    del lines[entry.start_line : entry.end_line + 1]
    return "".join(lines)


def save_grub_cfg(cfg_path: Path, content: str, dry_run: bool = False) -> CommandResult:
    """Write updated grub.cfg with pkexec (644 or 600 matching existing permissions)."""
    with tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False, encoding="utf-8") as stage:
        stage.write(content)
        stage_path = stage.name
    try:
        os.chmod(stage_path, 0o644)
        lines = [f"install -m 644 {shlex.quote(stage_path)} {shlex.quote(str(cfg_path))}"]
        return run_privileged_script(lines, dry_run=dry_run)
    finally:
        try:
            os.unlink(stage_path)
        except OSError:
            pass


# --- Boot Loader Specification (BLS) support (Fedora/RHEL) ---

def parse_bls_entry(path: Path, text: str) -> BlsEntry:
    """Parse a /boot/loader/entries/*.conf BLS file."""
    entry = BlsEntry(path=path)
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            entry.extra_lines.append(raw_line)
            continue
        parts = line.split(None, 1)
        key = parts[0]
        val = parts[1].strip() if len(parts) > 1 else ""
        if key == "title":
            entry.title = val
        elif key == "version":
            entry.version = val
        elif key == "linux":
            entry.linux = val
        elif key == "initrd":
            entry.initrd = val
        elif key == "options":
            entry.options = val
        else:
            entry.extra_lines.append(raw_line)
    return entry


def serialize_bls_entry(entry: BlsEntry) -> str:
    """Serialize a BlsEntry back into .conf format."""
    out: list[str] = []
    if entry.title:
        out.append(f"title {entry.title}")
    if entry.version:
        out.append(f"version {entry.version}")
    if entry.linux:
        out.append(f"linux {entry.linux}")
    if entry.initrd:
        out.append(f"initrd {entry.initrd}")
    if entry.options:
        out.append(f"options {entry.options}")
    out.extend(entry.extra_lines)
    return "\n".join(out).rstrip() + "\n"


def discover_bls_entries(bls_dir: Path) -> list[BlsEntry]:
    """Read all readable *.conf files in /boot/loader/entries."""
    if not bls_dir.is_dir():
        return []
    result: list[BlsEntry] = []
    try:
        files = sorted(bls_dir.glob("*.conf"))
    except OSError:
        return []
    for f in files:
        try:
            result.append(parse_bls_entry(f, f.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return result


def save_bls_entry(entry: BlsEntry, dry_run: bool = False) -> CommandResult:
    """Save a modified BLS .conf file via pkexec."""
    content = serialize_bls_entry(entry)
    with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False, encoding="utf-8") as stage:
        stage.write(content)
        stage_path = stage.name
    try:
        os.chmod(stage_path, 0o644)
        lines = [f"install -m 644 {shlex.quote(stage_path)} {shlex.quote(str(entry.path))}"]
        return run_privileged_script(lines, dry_run=dry_run)
    finally:
        try:
            os.unlink(stage_path)
        except OSError:
            pass


# --- Custom Entries (40_custom & openSUSE custom.cfg) ---

_DEFAULT_40_CUSTOM_HEADER = """#!/bin/sh
exec tail -n +3 $0
# This file provides an easy way to add custom menu entries.  Simply type the
# menu entries you want to add after this comment.  Be careful not to change
# the 'exec tail' line above.
"""


def parse_40_custom(text: str) -> tuple[str, list[CustomMenuEntry]]:
    """Split /etc/grub.d/40_custom (or custom.cfg) into (header_text, list_of_CustomMenuEntry)."""
    lines = text.splitlines(keepends=True)
    header_lines: list[str] = []
    entries: list[CustomMenuEntry] = []

    i = 0
    found_first = False
    while i < len(lines):
        line = lines[i]
        m = _MENUENTRY_RE.match(line)
        if m:
            found_first = True
            title = m.group("title")
            block_lines = [line]
            depth = line.count("{") - line.count("}")
            i += 1
            while i < len(lines) and depth > 0:
                block_lines.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
            entries.append(CustomMenuEntry(title=title, body="".join(block_lines).strip()))
            continue
        if not found_first:
            header_lines.append(line)
        i += 1

    header = "".join(header_lines).strip()
    if not header:
        header = _DEFAULT_40_CUSTOM_HEADER.strip()
    return header, entries


def serialize_40_custom(header: str, entries: list[CustomMenuEntry]) -> str:
    """Serialize header + custom menuentry blocks."""
    parts = [header.rstrip()]
    for entry in entries:
        parts.append(entry.body.strip())
    return "\n\n".join(parts) + "\n"


def build_custom_entry_block(
    title: str,
    entry_type: str,
    root_hint: str = "hd0,gpt1",
    fs_uuid: str = "",
    kernel_path: str = "/boot/vmlinuz-linux",
    initrd_path: str = "/boot/initramfs-linux.img",
    kernel_args: str = "quiet",
    chainloader_path: str = "/EFI/Microsoft/Boot/bootmgfw.efi",
    iso_path: str = "/boot/isos/ubuntu.iso",
) -> CustomMenuEntry:
    """Generate a clean GRUB2 menuentry block, preferring UUID search when provided."""
    safe_title = title.replace("'", "'\\''")
    root_line = (
        f"    search --no-floppy --fs-uuid --set=root {fs_uuid.strip()}"
        if fs_uuid.strip()
        else f"    set root='({root_hint})'"
    )

    if entry_type == "Chainloader (Windows / EFI)":
        body = (
            f"menuentry '{safe_title}' --class windows --class os {{\n"
            f"    insmod part_gpt\n"
            f"    insmod fat\n"
            f"{root_line}\n"
            f"    chainloader {chainloader_path}\n"
            f"}}"
        )
    elif entry_type == "ISO Boot (Loopback)":
        loop_root = f"($root)" if fs_uuid.strip() else f"({root_hint})"
        body = (
            f"menuentry '{safe_title}' --class iso {{\n"
            f"{root_line}\n"
            f"    set isofile=\"{iso_path}\"\n"
            f"    loopback loop {loop_root}$isofile\n"
            f"    linux (loop)/casper/vmlinuz boot=casper iso-scan/filename=$isofile {kernel_args}\n"
            f"    initrd (loop)/casper/initrd\n"
            f"}}"
        )
    else:  # Linux Kernel
        body = (
            f"menuentry '{safe_title}' --class linux --class os {{\n"
            f"    insmod gzio\n"
            f"    insmod part_gpt\n"
            f"    insmod ext2\n"
            f"{root_line}\n"
            f"    linux {kernel_path} {kernel_args}\n"
            f"    initrd {initrd_path}\n"
            f"}}"
        )
    return CustomMenuEntry(title=title, body=body)


def rename_custom_entry(entry: CustomMenuEntry, new_title: str) -> CustomMenuEntry:
    """Rename the title of an existing CustomMenuEntry block."""
    safe_title = new_title.replace("'", "'\\''")
    updated_body = re.sub(
        r"""(^\s*menuentry\s+)(['"]).*?\2""",
        rf"\1'{safe_title}'",
        entry.body,
        count=1,
        flags=re.MULTILINE,
    )
    return CustomMenuEntry(title=new_title, body=updated_body)


def save_40_custom_and_update(
    target_path: Path,
    content: str,
    mkconfig_cmd: list[str],
    dry_run: bool = False,
    run_mkconfig: bool = True,
    mode: int = 0o755,
) -> CommandResult:
    """Save /etc/grub.d/40_custom (executable 755) or custom.cfg (644) and optionally run mkconfig."""
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8") as stage:
        stage.write(content)
        stage_path = stage.name
    try:
        os.chmod(stage_path, mode)
        lines = [f"install -m {oct(mode)[2:]} {shlex.quote(stage_path)} {shlex.quote(str(target_path))}"]
        if run_mkconfig and mkconfig_cmd:
            lines.append(" ".join(shlex.quote(c) for c in mkconfig_cmd))
        return run_privileged_script(lines, dry_run=dry_run)
    finally:
        try:
            os.unlink(stage_path)
        except OSError:
            pass
