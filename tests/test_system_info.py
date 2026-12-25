"""Tests for OS release parsing and system info detection."""

from grub_helper.app_settings import AppSettings
from grub_helper.core.system_info import classify_distro_family, detect_system_info, parse_os_release


def test_classify_distro_family():
    assert classify_distro_family("fedora", "") == "fedora"
    assert classify_distro_family("ubuntu", "debian") == "debian"
    assert classify_distro_family("cachyos", "arch") == "arch"
    assert classify_distro_family("opensuse-tumbleweed", "opensuse suse") == "suse"


def test_parse_os_release():
    sample = 'NAME="Arch Linux"\nPRETTY_NAME="Arch Linux"\nID=arch\nID_LIKE=archlinux\n'
    parsed = parse_os_release(sample)
    assert parsed["PRETTY_NAME"] == "Arch Linux"
    assert parsed["ID"] == "arch"


def test_detect_system_info_respects_overrides(tmp_path):
    custom_grub = tmp_path / "default_grub"
    custom_grub.write_text("GRUB_TIMEOUT=3\n", encoding="utf-8")
    settings = AppSettings(
        custom_default_grub_path=str(custom_grub),
        custom_grub_dir=str(tmp_path),
        custom_themes_dir=str(tmp_path / "themes"),
        custom_mkconfig_cmd="echo ok",
    )
    info = detect_system_info(settings)
    assert info.default_grub_path == custom_grub
    assert info.grub_dir == tmp_path
    assert info.themes_dir == tmp_path / "themes"
    assert info.mkconfig_cmd == ["echo", "ok"]
