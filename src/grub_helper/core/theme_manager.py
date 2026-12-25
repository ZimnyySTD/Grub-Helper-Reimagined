"""Universal GRUB2 theme discovery, archive extraction, and theme.txt management."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from grub_helper.core.privilege import CommandResult, run_privileged_script

SUPPORTED_ARCHIVE_SUFFIXES = (".zip", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tar")


@dataclass
class GrubThemeInfo:
    """Represents an installed or discovered GRUB2 theme."""

    name: str
    directory: Path
    theme_txt: Path
    properties: dict[str, str] = field(default_factory=dict)
    background_image: Path | None = None
    has_icons: bool = False
    is_active: bool = False

    @property
    def display_title(self) -> str:
        title = self.properties.get("title-text", "").strip()
        return title if title else self.name


def parse_theme_txt(text: str) -> dict[str, str]:
    """Parse top-level key: value properties from a GRUB theme.txt file."""
    props: dict[str, str] = {}
    in_component = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("+") or "{" in line:
            in_component = True
            continue
        if "}" in line:
            in_component = False
            continue
        if in_component:
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            props[key.strip()] = val.strip().strip('"').strip("'")
    return props


def inspect_theme_dir(theme_dir: Path, active_theme_path: str = "") -> GrubThemeInfo | None:
    """Inspect a directory for theme.txt and return GrubThemeInfo if valid."""
    theme_txt = theme_dir / "theme.txt"
    if not theme_txt.is_file():
        return None
    try:
        content = theme_txt.read_text(encoding="utf-8", errors="replace")
    except OSError:
        content = ""
    props = parse_theme_txt(content)

    bg_path: Path | None = None
    desktop_img = props.get("desktop-image", "")
    if desktop_img:
        candidate = theme_dir / desktop_img
        if candidate.is_file():
            bg_path = candidate
    if bg_path is None:
        for fallback in ("background.png", "background.jpg", "background.jpeg", "bg.png"):
            cand = theme_dir / fallback
            if cand.is_file():
                bg_path = cand
                break

    has_icons = (theme_dir / "icons").is_dir()
    is_active = False
    if active_theme_path:
        try:
            is_active = Path(active_theme_path).resolve() == theme_txt.resolve()
        except OSError:
            is_active = active_theme_path.strip() == str(theme_txt)

    return GrubThemeInfo(
        name=theme_dir.name,
        directory=theme_dir,
        theme_txt=theme_txt,
        properties=props,
        background_image=bg_path,
        has_icons=has_icons,
        is_active=is_active,
    )


def discover_installed_themes(
    themes_dirs: list[Path],
    active_theme_path: str = "",
) -> list[GrubThemeInfo]:
    """Scan all candidate GRUB theme directories for installed themes."""
    seen_dirs: set[Path] = set()
    themes: list[GrubThemeInfo] = []

    for base_dir in themes_dirs:
        if not base_dir.is_dir():
            continue
        try:
            children = sorted(base_dir.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            try:
                resolved = child.resolve()
            except OSError:
                resolved = child
            if resolved in seen_dirs:
                continue
            info = inspect_theme_dir(child, active_theme_path=active_theme_path)
            if info:
                seen_dirs.add(resolved)
                themes.append(info)
    return themes


def _safe_extract_zip(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            target = (dest_dir / member.filename).resolve()
            if not str(target).startswith(str(dest_resolved) + os.sep) and target != dest_resolved:
                raise ValueError(f"Unsafe path in zip archive: {member.filename}")
        zf.extractall(dest_dir)


def _safe_extract_tar(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with tarfile.open(archive_path, "r:*") as tf:
        for member in tf.getmembers():
            target = (dest_dir / member.name).resolve()
            if not str(target).startswith(str(dest_resolved) + os.sep) and target != dest_resolved:
                raise ValueError(f"Unsafe path in tar archive: {member.name}")
        tf.extractall(dest_dir, filter="data")


def find_themes_in_source(source_path: Path) -> tuple[list[GrubThemeInfo], Path | None]:
    """
    Accept a folder or compressed archive (.zip, .tar.gz, .tar.xz, .tar.bz2, .tar),
    extract if needed into a temporary directory, and discover all theme.txt variants.

    Returns (discovered_themes, temp_dir_to_cleanup_or_None).
    """
    temp_dir: Path | None = None
    search_root: Path

    if source_path.is_dir():
        search_root = source_path
    elif source_path.is_file():
        temp_dir = Path(tempfile.mkdtemp(prefix="grub_helper_theme_"))
        lower_name = source_path.name.lower()
        try:
            if lower_name.endswith(".zip"):
                _safe_extract_zip(source_path, temp_dir)
            elif any(lower_name.endswith(s) for s in (".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tar")):
                _safe_extract_tar(source_path, temp_dir)
            else:
                raise ValueError(f"Unsupported archive format: {source_path.name}")
        except Exception:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        search_root = temp_dir
    else:
        raise FileNotFoundError(f"Source not found: {source_path}")

    discovered: list[GrubThemeInfo] = []
    for theme_txt in sorted(search_root.rglob("theme.txt")):
        theme_dir = theme_txt.parent
        info = inspect_theme_dir(theme_dir)
        if info:
            # Give a more descriptive name if nested (e.g., archive/1080p -> mytheme-1080p)
            rel = theme_dir.relative_to(search_root)
            if rel.parts and rel.parts != (".",):
                clean_parts = [p for p in rel.parts if p not in (".", "themes", "theme")]
                if clean_parts:
                    info.name = "-".join(clean_parts[-2:]) if len(clean_parts) >= 2 else clean_parts[-1]
            else:
                info.name = source_path.stem.split(".")[0]
            # Sanitize name
            info.name = re.sub(r"[^A-Za-z0-9._-]+", "-", info.name).strip("-") or "custom-theme"
            discovered.append(info)

    return discovered, temp_dir


def install_theme_to_system(
    source_dir: Path,
    target_themes_dir: Path,
    theme_name: str,
    dry_run: bool = False,
) -> CommandResult:
    """Install a theme directory into the system GRUB themes directory."""
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", theme_name).strip("-") or "custom-theme"
    dest_dir = target_themes_dir / safe_name

    lines = [
        f"mkdir -p {shlex.quote(str(target_themes_dir))}",
        f"rm -rf {shlex.quote(str(dest_dir))}",
        f"cp -r {shlex.quote(str(source_dir))} {shlex.quote(str(dest_dir))}",
        f"chmod -R a+rX {shlex.quote(str(dest_dir))}",
    ]
    return run_privileged_script(lines, dry_run=dry_run)


def uninstall_theme_from_system(
    theme_dir: Path,
    dry_run: bool = False,
) -> CommandResult:
    """Remove an installed GRUB theme directory."""
    lines = [f"rm -rf {shlex.quote(str(theme_dir))}"]
    return run_privileged_script(lines, dry_run=dry_run)


def save_theme_txt(
    theme_txt_path: Path,
    new_content: str,
    dry_run: bool = False,
) -> CommandResult:
    """Save modified theme.txt content with pkexec."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as stage:
        stage.write(new_content)
        stage_path = stage.name
    try:
        os.chmod(stage_path, 0o644)
        lines = [f"install -m 644 {shlex.quote(stage_path)} {shlex.quote(str(theme_txt_path))}"]
        return run_privileged_script(lines, dry_run=dry_run)
    finally:
        try:
            os.unlink(stage_path)
        except OSError:
            pass


def replace_theme_background(
    theme_info: GrubThemeInfo,
    image_path: Path,
    dry_run: bool = False,
) -> CommandResult:
    """Copy a new background image into the theme directory and update desktop-image in theme.txt."""
    ext = image_path.suffix.lower() or ".png"
    target_img_name = f"background_custom{ext}"
    target_img_path = theme_info.directory / target_img_name

    content = theme_info.theme_txt.read_text(encoding="utf-8", errors="replace")
    if re.search(r"^\s*desktop-image\s*:", content, flags=re.MULTILINE):
        updated = re.sub(
            r'^(\s*desktop-image\s*:\s*).*$',
            f'\\1"{target_img_name}"',
            content,
            count=1,
            flags=re.MULTILINE,
        )
    else:
        updated = f'desktop-image: "{target_img_name}"\n' + content

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as stage:
        stage.write(updated)
        stage_txt = stage.name

    try:
        os.chmod(stage_txt, 0o644)
        lines = [
            f"install -m 644 {shlex.quote(str(image_path))} {shlex.quote(str(target_img_path))}",
            f"install -m 644 {shlex.quote(stage_txt)} {shlex.quote(str(theme_info.theme_txt))}",
        ]
        return run_privileged_script(lines, dry_run=dry_run)
    finally:
        try:
            os.unlink(stage_txt)
        except OSError:
            pass
