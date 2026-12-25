"""Tests for grub.cfg boot entry parsing and 40_custom management."""

from grub_helper.core.boot_entries import (
    build_custom_entry_block,
    parse_40_custom,
    parse_bls_entry,
    parse_grub_cfg_entries,
    remove_grub_cfg_entry,
    rename_custom_entry,
    rename_grub_cfg_entry,
    serialize_40_custom,
    serialize_bls_entry,
    update_grub_cfg_entry_kernel_args,
)

SAMPLE_CFG = """
menuentry 'Arch Linux' --class arch --class gnu-linux {
    linux /vmlinuz-linux root=UUID=1234
}
submenu 'Advanced options for Arch Linux' --class arch {
    menuentry 'Arch Linux (fallback initramfs)' --class arch {
        linux /vmlinuz-linux
    }
}
menuentry 'Windows Boot Manager' --class windows {
    chainloader /EFI/Microsoft/Boot/bootmgfw.efi
}
"""


def test_parse_grub_cfg_entries():
    entries = parse_grub_cfg_entries(SAMPLE_CFG)
    assert len(entries) == 3
    assert entries[0].index_path == "0"
    assert entries[0].title == "Arch Linux"
    assert entries[1].index_path == "1>0"
    assert entries[1].source_hint == "Recovery"
    assert entries[1].submenu == "Advanced options for Arch Linux"
    assert entries[2].index_path == "2"
    assert entries[2].source_hint == "Windows"


def test_40_custom_round_trip():
    e1 = build_custom_entry_block("My Windows", "Chainloader (Windows / EFI)")
    e2 = build_custom_entry_block("My Linux", "Linux Kernel")
    text = serialize_40_custom("#!/bin/sh\nexec tail -n +3 $0", [e1, e2])

    header, parsed = parse_40_custom(text)
    assert "exec tail -n +3 $0" in header
    assert len(parsed) == 2
    assert parsed[0].title == "My Windows"

    renamed = rename_custom_entry(parsed[0], "Windows 11 Pro")
    assert renamed.title == "Windows 11 Pro"
    assert "menuentry 'Windows 11 Pro'" in renamed.body


def test_grub_cfg_edit_rename_args_remove():
    entries = parse_grub_cfg_entries(SAMPLE_CFG)
    renamed = rename_grub_cfg_entry(SAMPLE_CFG, entries[0], "My Arch")
    assert "menuentry 'My Arch'" in renamed

    entries2 = parse_grub_cfg_entries(renamed)
    updated = update_grub_cfg_entry_kernel_args(renamed, entries2[0], "root=UUID=1234 quiet loglevel=3")
    assert "linux /vmlinuz-linux root=UUID=1234 quiet loglevel=3" in updated

    entries3 = parse_grub_cfg_entries(updated)
    removed = remove_grub_cfg_entry(updated, entries3[2])
    assert "Windows Boot Manager" not in removed


def test_bls_parse_and_serialize(tmp_path):
    bls_text = (
        "title Fedora Linux (6.8.9-300.fc40.x86_64) 40\n"
        "version 6.8.9-300.fc40.x86_64\n"
        "linux /vmlinuz-6.8.9-300.fc40.x86_64\n"
        "initrd /initramfs-6.8.9-300.fc40.x86_64.img\n"
        "options root=UUID=abcd ro quiet rhgb\n"
    )
    entry = parse_bls_entry(tmp_path / "fedora.conf", bls_text)
    assert entry.title.startswith("Fedora Linux")
    assert "rhgb" in entry.options
    entry.title = "Fedora Custom"
    out = serialize_bls_entry(entry)
    assert "title Fedora Custom\n" in out
    assert "options root=UUID=abcd ro quiet rhgb\n" in out


def test_uuid_custom_entry():
    e = build_custom_entry_block("Linux UUID", "Linux Kernel", fs_uuid="1234-ABCD")
    assert "search --no-floppy --fs-uuid --set=root 1234-ABCD" in e.body
