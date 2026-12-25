"""Persistent application settings for Grub Helper."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


def default_config_path() -> Path:
    return Path.home() / ".config" / "grub-helper" / "settings.json"


def default_backup_dir() -> Path:
    return Path.home() / ".local" / "share" / "grub-helper" / "backups"


@dataclass
class AppSettings:
    """User preferences and path overrides."""

    ui_theme: str = "auto"  # "auto" (match rice/DE), "dark", "light", "system"
    accent_color: str = "#3b82f6"
    auto_backup: bool = True
    max_backups: int = 25
    dry_run_mode: bool = False
    confirm_before_apply: bool = True
    custom_default_grub_path: str = ""
    custom_grub_dir: str = ""
    custom_themes_dir: str = ""
    custom_mkconfig_cmd: str = ""
    backup_dir: str = ""

    def resolved_backup_dir(self) -> Path:
        if self.backup_dir.strip():
            return Path(self.backup_dir).expanduser()
        return default_backup_dir()

    @classmethod
    def load(cls, path: Path | None = None) -> "AppSettings":
        target = path or default_config_path()
        if not target.exists():
            return cls()
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            valid_fields = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
            filtered = {k: v for k, v in data.items() if k in valid_fields}
            return cls(**filtered)
        except Exception:
            return cls()

    def save(self, path: Path | None = None) -> None:
        target = path or default_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
