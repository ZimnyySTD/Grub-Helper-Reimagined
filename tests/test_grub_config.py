"""Tests for database-style /etc/default/grub parsing and round-trip serialization."""

from grub_helper.core.grub_config import GrubConfigDocument

SAMPLE_GRUB = """# If you change this file, run 'update-grub' afterwards.
GRUB_DEFAULT=0
GRUB_TIMEOUT=5
GRUB_DISTRIBUTOR="Arch"
GRUB_CMDLINE_LINUX_DEFAULT="loglevel=3 quiet"
#GRUB_DISABLE_OS_PROBER=false
"""


def test_parse_and_round_trip():
    doc = GrubConfigDocument.parse(SAMPLE_GRUB)
    assert doc.get_active_value("GRUB_DEFAULT") == "0"
    assert doc.get_active_value("GRUB_TIMEOUT") == "5"
    assert doc.get_active_value("GRUB_DISTRIBUTOR") == "Arch"

    os_prober = doc.get("GRUB_DISABLE_OS_PROBER")
    assert os_prober is not None
    assert os_prober.enabled is False
    assert os_prober.value == "false"

    # Toggle on and modify timeout
    doc.toggle_entry("GRUB_DISABLE_OS_PROBER", True)
    doc.set_entry("GRUB_TIMEOUT", "10", enabled=True)
    doc.set_entry("GRUB_THEME", "/boot/grub/themes/demo/theme.txt", enabled=True)

    out = doc.to_text()
    assert "# If you change this file" in out
    assert "GRUB_TIMEOUT=10" in out
    assert "GRUB_DISABLE_OS_PROBER=false" in out
    assert "#GRUB_DISABLE_OS_PROBER=false" not in out
    assert 'GRUB_THEME="/boot/grub/themes/demo/theme.txt"' in out or "GRUB_THEME=/boot/grub/themes/demo/theme.txt" in out


def test_remove_and_diff():
    doc = GrubConfigDocument.parse(SAMPLE_GRUB)
    assert doc.remove_entry("GRUB_TIMEOUT") is True
    assert doc.remove_entry("NON_EXISTENT") is False
    diff = doc.unified_diff(SAMPLE_GRUB)
    assert "-GRUB_TIMEOUT=5" in diff
