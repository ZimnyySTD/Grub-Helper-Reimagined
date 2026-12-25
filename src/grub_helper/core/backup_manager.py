"""Timestamped backup & rollback manager for GRUB configuration files."""

from __future__ import annotations

import difflib
import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class BackupRecord:
    """Metadata for a saved GRUB configuration snapshot."""

    id: str
    path: Path
    created_at: str
    label: str
    files: list[str]


class BackupManager:
    """Creates, lists, diffs, and prunes GRUB config backups."""

    def __init__(self, backup_dir: Path, max_backups: int = 25) -> None:
        self.backup_dir = backup_dir
        self.max_backups = max_backups

    def create_backup(
        self,
        files_to_backup: list[Path],
        label: str = "Manual backup",
    ) -> BackupRecord | None:
        """Snapshot readable files into a timestamped directory."""
        existing = [p for p in files_to_backup if p.exists() and p.is_file()]
        if not existing:
            return None

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_label = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in label).strip("_") or "backup"
        record_id = f"{stamp}_{safe_label}"
        dest_dir = self.backup_dir / record_id
        counter = 1
        while dest_dir.exists():
            record_id = f"{stamp}_{counter}_{safe_label}"
            dest_dir = self.backup_dir / record_id
            counter += 1

        dest_dir.mkdir(parents=True, exist_ok=True)
        saved_names: list[str] = []
        for src in existing:
            try:
                content = src.read_text(encoding="utf-8", errors="replace")
                (dest_dir / src.name).write_text(content, encoding="utf-8")
                saved_names.append(src.name)
            except OSError:
                continue

        if not saved_names:
            shutil.rmtree(dest_dir, ignore_errors=True)
            return None

        meta = {
            "id": record_id,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "label": label,
            "files": saved_names,
            "sources": {p.name: str(p) for p in existing if p.name in saved_names},
        }
        (dest_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        self._prune()
        return BackupRecord(
            id=record_id,
            path=dest_dir,
            created_at=meta["created_at"],
            label=label,
            files=saved_names,
        )

    def list_backups(self) -> list[BackupRecord]:
        """Return all backups ordered newest-first."""
        if not self.backup_dir.exists():
            return []
        records: list[BackupRecord] = []
        for child in sorted(self.backup_dir.iterdir(), reverse=True):
            if not child.is_dir():
                continue
            meta_file = child / "metadata.json"
            if meta_file.exists():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    records.append(
                        BackupRecord(
                            id=meta.get("id", child.name),
                            path=child,
                            created_at=meta.get("created_at", ""),
                            label=meta.get("label", child.name),
                            files=list(meta.get("files", [])),
                        )
                    )
                    continue
                except Exception:
                    pass
            files = [f.name for f in child.iterdir() if f.is_file() and f.name != "metadata.json"]
            records.append(
                BackupRecord(
                    id=child.name,
                    path=child,
                    created_at="",
                    label=child.name,
                    files=files,
                )
            )
        return records

    def read_backup_file(self, record: BackupRecord, filename: str) -> str | None:
        target = record.path / filename
        if not target.exists():
            return None
        return target.read_text(encoding="utf-8", errors="replace")

    def diff_against_current(self, record: BackupRecord, filename: str, current_path: Path) -> str:
        backup_text = self.read_backup_file(record, filename)
        if backup_text is None:
            return f"File '{filename}' not present in backup."
        current_text = ""
        if current_path.exists():
            current_text = current_path.read_text(encoding="utf-8", errors="replace")
        return "".join(
            difflib.unified_diff(
                current_text.splitlines(keepends=True),
                backup_text.splitlines(keepends=True),
                fromfile=f"{current_path} (current)",
                tofile=f"{record.id}/{filename} (backup)",
            )
        )

    def delete_backup(self, record: BackupRecord) -> None:
        if record.path.exists():
            shutil.rmtree(record.path, ignore_errors=True)

    def _prune(self) -> None:
        if self.max_backups <= 0:
            return
        records = self.list_backups()
        for old in records[self.max_backups :]:
            self.delete_backup(old)
