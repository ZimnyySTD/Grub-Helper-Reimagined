"""Tests for universal GRUB theme discovery & archive extraction."""

import shutil
import tarfile
import zipfile
from pathlib import Path

import pytest

from grub_helper.core.theme_manager import (
    discover_installed_themes,
    find_themes_in_source,
    parse_theme_txt,
)


def test_parse_theme_txt():
    txt = """
    # Header comment
    title-text: "My Cool Theme"
    desktop-image: "bg.png"
    desktop-color: "#000000"
    + boot_menu {
        item_color = "#ffffff"
    }
    """
    props = parse_theme_txt(txt)
    assert props["title-text"] == "My Cool Theme"
    assert props["desktop-image"] == "bg.png"
    assert props["desktop-color"] == "#000000"
    assert "item_color" not in props


def test_find_themes_in_zip_and_tar(tmp_path):
    src = tmp_path / "src_theme"
    (src / "1080p").mkdir(parents=True)
    (src / "4k").mkdir(parents=True)
    (src / "1080p" / "theme.txt").write_text('title-text: "1080p"\ndesktop-image: "bg.png"\n', encoding="utf-8")
    (src / "1080p" / "bg.png").write_bytes(b"PNG")
    (src / "4k" / "theme.txt").write_text('title-text: "4k"\n', encoding="utf-8")

    zip_path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for f in src.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(src))

    found, temp_dir = find_themes_in_source(zip_path)
    try:
        assert len(found) == 2
        names = {t.name for t in found}
        assert "1080p" in names
        assert "4k" in names
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)

    tar_path = tmp_path / "bundle.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(src, arcname="my-theme")

    found_tar, temp_tar = find_themes_in_source(tar_path)
    try:
        assert len(found_tar) == 2
    finally:
        if temp_tar:
            shutil.rmtree(temp_tar, ignore_errors=True)


def test_zip_slip_blocked(tmp_path):
    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.txt", "nope")
    with pytest.raises(ValueError, match="Unsafe path"):
        find_themes_in_source(bad_zip)


def test_discover_installed_themes(tmp_path):
    tdir = tmp_path / "themes" / "stellar"
    tdir.mkdir(parents=True)
    (tdir / "theme.txt").write_text('title-text: "Stellar"\n', encoding="utf-8")
    installed = discover_installed_themes([tmp_path / "themes"], active_theme_path=str(tdir / "theme.txt"))
    assert len(installed) == 1
    assert installed[0].is_active is True
    assert installed[0].display_title == "Stellar"
