"""Tests for BackupManager."""

from grub_helper.core.backup_manager import BackupManager


def test_backup_create_diff_prune(tmp_path):
    cfg = tmp_path / "grub"
    cfg.write_text("GRUB_TIMEOUT=5\n", encoding="utf-8")

    mgr = BackupManager(tmp_path / "backups", max_backups=2)
    r1 = mgr.create_backup([cfg], label="First")
    assert r1 is not None

    cfg.write_text("GRUB_TIMEOUT=10\n", encoding="utf-8")
    diff = mgr.diff_against_current(r1, "grub", cfg)
    assert "-GRUB_TIMEOUT=10" in diff
    assert "+GRUB_TIMEOUT=5" in diff

    mgr.create_backup([cfg], label="Second")
    mgr.create_backup([cfg], label="Third")
    assert len(mgr.list_backups()) == 2
